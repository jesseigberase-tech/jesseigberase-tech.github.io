"""
Parametric 3D model of the TEMA BEM methanol cooler, built headless in FreeCAD.

Every dimension comes from design.json (written by sizing.py), so changing the
process basis and re-running both scripts regenerates a consistent exchanger.

Run with FreeCAD's Python (no GUI needed):
    freecadcmd build_model.py          # or: <FreeCAD>/bin/python build_model.py
Outputs (in ./out):
    heat_exchanger.FCStd   native FreeCAD document, one object per part
    heat_exchanger.step    AP214 STEP, opens in SolidWorks / Inventor / Fusion
    heat_exchanger.glb     lightweight mesh for the web viewer and renders
    bom.json               bill of materials

Coordinates (mm): X along the exchanger axis, origin on the front tubesheet's
channel-side face, Z up, Y horizontal.
"""
import json
import math
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.append(HERE)

import FreeCAD as App  # noqa: E402
import Part  # noqa: E402
from FreeCAD import Vector as V, Placement, Rotation, Matrix  # noqa: E402

X, Y, Z = V(1, 0, 0), V(0, 1, 0), V(0, 0, 1)

# ----------------------------------------------------------------------------
# primitives
# ----------------------------------------------------------------------------
def cyl(r, length, base=V(0, 0, 0), axis=X):
    return Part.makeCylinder(r, length, base, axis)


def pipe(ro, ri, length, base=V(0, 0, 0), axis=X):
    return cyl(ro, length, base, axis).cut(cyl(ri, length, base, axis))


def box(x0, x1, y0, y1, z0, z1):
    return Part.makeBox(x1 - x0, y1 - y0, z1 - z0, V(x0, y0, z0))


def bolt_circle_holes(bc, n, d, length, x0, axis=X):
    """n holes on a bolt circle, straddling the vertical/horizontal centrelines."""
    holes = []
    for i in range(n):
        a = 2 * math.pi * (i + 0.5) / n
        holes.append(cyl(d / 2, length, V(x0, bc / 2 * math.cos(a), bc / 2 * math.sin(a)), axis))
    return Part.makeCompound(holes)


def ellipsoid_half(a_radial, b_axial, x0, direction):
    """Solid half-ellipsoid (2:1 head shape) starting at x0 bulging in `direction` (+1/-1).
    Built by revolving a quarter ellipse about the X axis."""
    e = Part.Ellipse(V(0, 0, a_radial), V(-b_axial, 0, 0), V(0, 0, 0))
    arc = Part.ArcOfEllipse(e, 0, math.pi / 2).toShape()
    w = Part.Wire([arc, Part.makeLine(V(-b_axial, 0, 0), V(0, 0, 0)), Part.makeLine(V(0, 0, 0), V(0, 0, a_radial))])
    s = Part.Face(w).revolve(V(0, 0, 0), X, 360)
    s = Part.Solid(Part.Shell(s.Faces)) if s.ShapeType != "Solid" else s
    if direction > 0:
        s = s.mirror(V(0, 0, 0), X)
    s.translate(V(x0, 0, 0))
    return s


def hex_nut(af, h, hole, x0):
    """Hex nut along X, across-flats af, thickness h."""
    r = af / math.sqrt(3)
    pts = [V(x0, r * math.cos(math.radians(60 * i + 30)), r * math.sin(math.radians(60 * i + 30)))
           for i in range(7)]
    face = Part.Face(Part.makePolygon(pts))
    nut = face.extrude(V(h, 0, 0))
    return nut.cut(cyl(hole / 2, h, V(x0, 0, 0)))


# ----------------------------------------------------------------------------
# components
# ----------------------------------------------------------------------------
def weld_neck_flange_z(fl, pipe_od, pipe_id, face_z):
    """WN flange along +Z with its face at z=face_z (B16.5 nominal dims)."""
    t, hub, ylen = fl["t"], fl["hub"], fl["len"]
    disc = cyl(fl["od"] / 2, t, V(0, 0, face_z - t), Z)
    cone = Part.makeCone(pipe_od / 2, hub / 2, ylen - t, V(0, 0, face_z - ylen), Z)
    f = disc.fuse(cone)
    f = f.cut(cyl(pipe_id / 2, ylen + 1, V(0, 0, face_z - ylen - 0.5), Z))
    holes = []
    for i in range(fl["n"]):
        a = 2 * math.pi * (i + 0.5) / fl["n"]
        holes.append(cyl(fl["hole"] / 2, t + 2,
                         V(fl["bc"] / 2 * math.cos(a), fl["bc"] / 2 * math.sin(a), face_z - t - 1), Z))
    return f.cut(Part.makeCompound(holes))


def nozzle_shape(pipe_od, wall, fl, vessel_ri, face_r):
    """Nozzle (pipe + WN flange) on a vessel whose axis is X, pointing +Z.
    The pipe is trimmed flush with the vessel bore. Returns (nozzle, bore_cutter)."""
    pid = pipe_od - 2 * wall
    p_len = face_r - fl["len"] + 0.01
    p = pipe(pipe_od / 2, pid / 2, p_len, V(0, 0, 0), Z)
    p = p.cut(cyl(vessel_ri, 4000, V(-2000, 0, 0), X))
    f = weld_neck_flange_z(fl, pipe_od, pid, face_r)
    noz = p.fuse(f).removeSplitter()
    bore = cyl(pid / 2, face_r, V(0, 0, 0), Z)
    return noz, bore


def place_nozzle(shape, x, up=True):
    s = shape.copy()
    if not up:
        s.rotate(V(0, 0, 0), X, 180)
    s.translate(V(x, 0, 0))
    return s


def build(d):
    g = d["geometry_mm"]
    Ro, Ri = g["shell_od"] / 2, g["shell_id"] / 2
    Lt, Tts = g["tube_length"], g["tubesheet_t"]
    do, di = g["tube_od"], g["tube_id"]
    fl = g["flange"]
    gasket = 3.0
    hub_len = fl["len"]
    tubes = g["tubes_yz"]
    rods = g["tie_rods_yz"]

    parts = []   # each: dict(name, shape (local), placements, material, bom)

    def add(key, name, shape, material, desc, placements=None, qty=None):
        placements = placements or [Placement()]
        parts.append({"key": key, "name": name, "shape": shape, "placements": placements,
                      "material": material, "desc": desc, "qty": qty or len(placements)})

    # ---- tubesheets (fixed, extended as flanges) --------------------------
    ts = cyl(fl["od"] / 2, Tts)
    hole_cut = [cyl(do / 2, Tts + 2, V(-1, y, z)) for y, z in tubes]
    ts = ts.cut(Part.makeCompound(hole_cut))
    ts = ts.cut(bolt_circle_holes(fl["bc"], fl["n"], fl["hole"], Tts + 2, -1))
    # tapped tie-rod holes (blind) on the shell side
    ts_front = ts.cut(Part.makeCompound([cyl(g["tie_rod_d"] / 2, 12, V(Tts - 12, y, z)) for y, z in rods]))
    ts_rear = ts
    add("ts_front", "Tubesheet, stationary (front)", ts_front, "steel",
        f"Tubesheet {fl['od']:.0f} OD x {Tts} thk, {len(tubes)} holes, SA-516-70")
    rear = ts_rear.copy()
    rear.translate(V(Lt - Tts, 0, 0))
    add("ts_rear", "Tubesheet, rear", rear, "steel",
        f"Tubesheet {fl['od']:.0f} OD x {Tts} thk, {len(tubes)} holes, SA-516-70")

    # ---- shell with nozzle bores ------------------------------------------
    shell = pipe(Ro, Ri, Lt - 2 * Tts, V(Tts, 0, 0))
    nsp = g["nozzle_shell_pipe"]
    face_r = Ro + g["nozzle_standout"]
    noz_s, bore_s = nozzle_shape(nsp[0], nsp[1], g["nozzle_shell_flange"], Ri, face_r)
    shell = shell.cut(place_nozzle(bore_s, g["nozzle_shell_x_in"], True))
    shell = shell.cut(place_nozzle(bore_s, g["nozzle_shell_x_out"], False))
    add("shell", "Shell", shell, "shell",
        f"NPS {g['shell_nps']} STD pipe, {g['shell_od']} OD x {g['shell_wall']} wall, SA-106 Gr B")
    add("noz_shell_in", "Nozzle N1, shell inlet", place_nozzle(noz_s, g["nozzle_shell_x_in"], True), "steel",
        f"NPS {g['nozzle_shell_nps']} Sch 40 + Cl.150 WN RF flange (methanol in)")
    add("noz_shell_out", "Nozzle N2, shell outlet", place_nozzle(noz_s, g["nozzle_shell_x_out"], False), "steel",
        f"NPS {g['nozzle_shell_nps']} Sch 40 + Cl.150 WN RF flange (methanol out)")

    # ---- tubes (one shape, many placements) --------------------------------
    tube = pipe(do / 2, di / 2, Lt)
    add("tube", "Tube", tube, "tube",
        f"{do} OD x {(do - di) / 2:.2f} wall (14 BWG) x {Lt:.0f} long, Admiralty brass SB-111",
        [Placement(V(0, y, z), Rotation()) for y, z in tubes])

    # ---- baffles ------------------------------------------------------------
    bt = g["baffle_t"]
    bod = g["baffle_od"]
    cut_z = Ri - g["baffle_cut"] * 2 * Ri
    baf = cyl(bod / 2, bt)
    baf = baf.cut(box(-1, bt + 1, -Ro, Ro, cut_z, Ro))          # window at top
    baf = baf.cut(Part.makeCompound([cyl(do / 2 + 0.4, bt + 2, V(-1, y, z)) for y, z in tubes]))
    baf = baf.cut(Part.makeCompound([cyl(g["tie_rod_d"] / 2 + 0.8, bt + 2, V(-1, y, z)) for y, z in rods]))
    bpl = []
    for i, x in enumerate(g["baffle_x"]):
        rot = Rotation(X, 0 if i % 2 == 0 else 180)      # alternate window top / bottom
        bpl.append(Placement(V(x, 0, 0), rot))
    add("baffle", "Baffle, segmental 25 % cut", baf, "baffle",
        f"{bod:.1f} OD x {bt} thk, horizontal cut, SA-516-70", bpl)

    # ---- tie rods + spacers ---------------------------------------------------
    bx = g["baffle_x"]
    rod = cyl(g["tie_rod_d"] / 2, bx[-1] + bt - (Tts - 12))
    rod.translate(V(Tts - 12, 0, 0))
    spacers = []
    prev = Tts
    for xb in bx:
        spacers.append(pipe(8.0, g["tie_rod_d"] / 2 + 0.5, xb - prev, V(prev, 0, 0)))
        prev = xb + bt
    rod_asm = Part.makeCompound([rod] + spacers)
    add("tierod", "Tie rod with spacers", rod_asm, "rod",
        f"{g['tie_rod_d']} dia tie rod + 16 OD spacer tube", [Placement(V(0, y, z), Rotation()) for y, z in rods])

    # ---- bonnets (front with pass partition, rear plain) -------------------
    ht = g["head_t"]

    def bonnet(cyl_len, front):
        """Built for the front end (extends to -X); mirrored for the rear."""
        x_face = -gasket                       # flange face
        x_tan = x_face - cyl_len               # head tangent line
        flange = cyl(fl["od"] / 2, fl["t"], V(x_face - fl["t"], 0, 0))
        hubc = Part.makeCone(fl["hub"] / 2, Ro, hub_len - fl["t"], V(x_face - fl["t"], 0, 0), V(-1, 0, 0))
        barrel = cyl(Ro, cyl_len, V(x_tan, 0, 0))
        head_o = ellipsoid_half(Ro, Ri / 2 + ht, x_tan, -1)
        outer = flange.fuse([hubc, barrel, head_o])
        inner = cyl(Ri, cyl_len + 1, V(x_tan, 0, 0)).fuse(ellipsoid_half(Ri, Ri / 2, x_tan + 0.01, -1))
        b = outer.cut(inner).removeSplitter()
        b = b.cut(bolt_circle_holes(fl["bc"], fl["n"], fl["hole"], fl["t"] + 2, x_face - fl["t"] - 1))
        part = None
        if front:
            slab = box(x_tan - Ri, x_face, -Ri, Ri, -g["partition_t"] / 2, g["partition_t"] / 2)
            part = slab.common(inner)
        return b, part, x_tan

    ntp = g["nozzle_tube_pipe"]
    noz_t, bore_t = nozzle_shape(ntp[0], ntp[1], g["nozzle_tube_flange"], Ri, face_r)
    front, partition, x_tan_f = bonnet(g["channel_cyl"], True)
    x_noz_t = -gasket - hub_len - (g["channel_cyl"] - hub_len) / 2
    front = front.cut(place_nozzle(bore_t, x_noz_t, True)).cut(place_nozzle(bore_t, x_noz_t, False))
    add("bonnet_front", "Front bonnet (channel)", front, "shell",
        f"NPS {g['shell_nps']} barrel + 2:1 ellipsoidal head + Cl.150 body flange")
    add("partition", "Pass partition plate", partition, "baffle", f"{g['partition_t']} thk, 2-pass, SA-516-70")
    add("noz_tube_in", "Nozzle N3, tube inlet", place_nozzle(noz_t, x_noz_t, False), "steel",
        f"NPS {g['nozzle_tube_nps']} Sch 40 + Cl.150 WN RF flange (cooling water in)")
    add("noz_tube_out", "Nozzle N4, tube outlet", place_nozzle(noz_t, x_noz_t, True), "steel",
        f"NPS {g['nozzle_tube_nps']} Sch 40 + Cl.150 WN RF flange (cooling water out)")

    rear_b, _, _ = bonnet(g["rear_cyl"], False)
    rear_b = rear_b.mirror(V(Lt / 2, 0, 0), X)
    add("bonnet_rear", "Rear bonnet", rear_b, "shell",
        f"NPS {g['shell_nps']} barrel + 2:1 ellipsoidal head + Cl.150 body flange")

    # ---- gaskets --------------------------------------------------------------
    gk = pipe(fl["hub"] / 2 + 10, Ri, gasket, V(-gasket, 0, 0))
    gk_part = box(-gasket, 0, -Ri, Ri, -g["partition_t"] / 2, g["partition_t"] / 2).common(cyl(Ri, gasket, V(-gasket, 0, 0)))
    gk_front = gk.fuse(gk_part).removeSplitter()
    add("gasket_front", "Gasket, front (with pass rib)", gk_front, "gasket", "3 thk spiral-wound / CAF, with partition rib")
    gk_rear = gk.copy()
    gk_rear.translate(V(Lt + gasket, 0, 0))
    add("gasket_rear", "Gasket, rear", gk_rear, "gasket", "3 thk spiral-wound / CAF")

    # ---- studs and nuts on both body joints --------------------------------
    bolt_d = fl["hole"] - 3.2
    nut_h, nut_af = bolt_d, 1.5 * bolt_d + 3.2
    clamp = fl["t"] + gasket + Tts
    stud_len = clamp + 2 * nut_h + 2 * 8
    stud = cyl(bolt_d / 2, stud_len, V(-(fl["t"] + gasket) - nut_h - 8, 0, 0))
    nut_a = hex_nut(nut_af, nut_h, bolt_d, -(fl["t"] + gasket) - nut_h)
    nut_b = hex_nut(nut_af, nut_h, bolt_d, Tts)
    stud_asm = Part.makeCompound([stud, nut_a, nut_b])
    spl = []
    for i in range(fl["n"]):
        a = 2 * math.pi * (i + 0.5) / fl["n"]
        y, z = fl["bc"] / 2 * math.cos(a), fl["bc"] / 2 * math.sin(a)
        spl.append(Placement(V(0, y, z), Rotation()))
        spl.append(Placement(V(Lt, y, z), Rotation(Z, 180)))
    add("stud", "Stud bolt with 2 heavy hex nuts", stud_asm, "bolt",
        f"{bolt_d:.1f} dia x {stud_len:.0f} long, SA-193 B7 / SA-194 2H", spl)

    # ---- saddles ---------------------------------------------------------------
    H = g["cl_height"]
    wp_t = 8.0
    Rw = Ro + wp_t
    half_w = 0.866 * Rw + 25
    base_t, base_w = 14.0, 160.0
    web_t, rib_t = 10.0, 10.0

    def saddle(sliding):
        base = box(-base_w / 2, base_w / 2, -half_w - 15, half_w + 15, -H, -H + base_t)
        web = box(-web_t / 2, web_t / 2, -half_w, half_w, -H + base_t, -0.45 * Rw)
        ribs = [box(-base_w / 2 + 5, base_w / 2 - 5, yr - rib_t / 2, yr + rib_t / 2, -H + base_t, 0)
                for yr in (-half_w + rib_t / 2, 0.0, half_w - rib_t / 2)]
        wear = pipe(Rw, Ro, 220, V(-110, 0, 0)).common(box(-120, 120, -Rw, Rw, -Rw - 1, -0.5 * Rw))
        s = base.fuse([web] + ribs).cut(cyl(Rw, 400, V(-200, 0, 0))).fuse(wear).removeSplitter()
        # anchor bolt holes (round on fixed saddle, slotted on sliding saddle)
        for yh in (-half_w + 30, half_w - 30):
            if sliding:
                slot = box(-20, 20, yh - 13, yh + 13, -H - 1, -H + base_t + 1).fuse(
                    [cyl(13, base_t + 2, V(sx, yh, -H - 1), Z) for sx in (-20, 20)])
            else:
                slot = cyl(13, base_t + 2, V(0, yh, -H - 1), Z)
            s = s.cut(slot)
        return s

    add("saddle_fixed", "Saddle, fixed", saddle(False), "saddle",
        f"Welded saddle, 120 deg contact, {wp_t:.0f} wear plate, CL height {H:.0f}",
        [Placement(V(g["saddle_x"][0], 0, 0), Rotation())])
    add("saddle_sliding", "Saddle, sliding (slotted)", saddle(True), "saddle",
        "As fixed saddle, slotted anchor holes for thermal growth",
        [Placement(V(g["saddle_x"][1], 0, 0), Rotation())])
    return parts


MATERIALS = {   # base colour (linear-ish sRGB), metalness, roughness
    "shell": ((0.16, 0.42, 0.47), 0.35, 0.45),
    "steel": ((0.62, 0.64, 0.66), 0.8, 0.35),
    "tube": ((0.86, 0.62, 0.33), 0.9, 0.3),
    "baffle": ((0.74, 0.76, 0.78), 0.7, 0.4),
    "rod": ((0.45, 0.47, 0.5), 0.8, 0.4),
    "gasket": ((0.12, 0.12, 0.12), 0.0, 0.8),
    "bolt": ((0.18, 0.19, 0.2), 0.7, 0.5),
    "saddle": ((0.22, 0.24, 0.27), 0.4, 0.6),
}


# ----------------------------------------------------------------------------
# exports
# ----------------------------------------------------------------------------
def placed_shapes(parts):
    for p in parts:
        for i, pl in enumerate(p["placements"]):
            s = p["shape"].copy()
            s.Placement = pl.multiply(p["shape"].Placement)
            yield p, i, s


def save_fcstd_and_step(parts, out):
    import Import
    doc = App.newDocument("HeatExchanger")
    objs = []
    for p in parts:
        grp = doc.addObject("App::DocumentObjectGroup", p["key"] + "_grp") if len(p["placements"]) > 1 else None
        if grp:
            grp.Label = p["name"] + f" x{len(p['placements'])}"
        for i, pl in enumerate(p["placements"]):
            o = doc.addObject("Part::Feature", f"{p['key']}_{i:03d}")
            o.Label = p["name"] if len(p["placements"]) == 1 else f"{p['name']} {i + 1:03d}"
            o.Shape = p["shape"].copy()
            o.Placement = pl.multiply(p["shape"].Placement)
            if grp:
                grp.addObject(o)
            objs.append(o)
    doc.recompute()
    fc = os.path.join(out, "heat_exchanger.FCStd")
    if os.path.exists(fc):
        os.remove(fc)
    doc.saveAs(fc)
    Import.export(objs, os.path.join(out, "heat_exchanger.step"))
    return doc


def mesh_face_data(shape, tol):
    import numpy as np
    import MeshPart
    P, N, I = [], [], []
    off = 0
    for f in shape.Faces:
        m = MeshPart.meshFromShape(Shape=f, LinearDeflection=tol, AngularDeflection=0.45, Relative=False)
        pts, tris = m.Topology
        if not tris:
            continue
        p = np.array([[v.x, v.y, v.z] for v in pts], dtype=np.float64)
        t = np.array(tris, dtype=np.int64)
        n = np.zeros_like(p)
        fn = np.cross(p[t[:, 1]] - p[t[:, 0]], p[t[:, 2]] - p[t[:, 0]])
        for k in range(3):
            np.add.at(n, t[:, k], fn)
        ln = np.linalg.norm(n, axis=1, keepdims=True)
        ln[ln == 0] = 1
        P.append(p)
        N.append(n / ln)
        I.append(t + off)
        off += len(p)
    return np.vstack(P), np.vstack(N), np.vstack(I)


def write_glb(parts, path, tol=0.4):
    """Minimal glTF 2.0 binary writer: one mesh per part, one node per placement.
    Node names carry the part key so the web viewer can toggle / clip groups."""
    import numpy as np
    buf = bytearray()
    views, accessors, meshes, nodes, materials = [], [], [], [], []
    mat_index = {}
    for k, (srgb, met, rough) in MATERIALS.items():
        rgb = [c ** 2.2 for c in srgb]          # glTF colour factors are linear
        mat_index[k] = len(materials)
        materials.append({"name": k, "pbrMetallicRoughness": {
            "baseColorFactor": [*rgb, 1.0], "metallicFactor": met, "roughnessFactor": rough},
            "doubleSided": True})

    def add_view(arr, target):
        nonlocal buf
        while len(buf) % 4:
            buf += b"\0"
        data = arr.tobytes()
        views.append({"buffer": 0, "byteOffset": len(buf), "byteLength": len(data), "target": target})
        buf += data
        return len(views) - 1

    for p in parts:
        # MM -> metres for glTF; keep shape local, put placement on the nodes
        P, N, I = mesh_face_data(p["shape"], tol)
        P = (P / 1000.0).astype(np.float32)
        N = N.astype(np.float32)
        I = I.astype(np.uint32).ravel()
        va = add_view(P, 34962)
        accessors.append({"bufferView": va, "componentType": 5126, "count": len(P), "type": "VEC3",
                          "min": P.min(0).tolist(), "max": P.max(0).tolist()})
        vn = add_view(N, 34962)
        accessors.append({"bufferView": vn, "componentType": 5126, "count": len(N), "type": "VEC3"})
        vi = add_view(I, 34963)
        accessors.append({"bufferView": vi, "componentType": 5125, "count": len(I), "type": "SCALAR"})
        mesh_i = len(meshes)
        meshes.append({"name": p["key"], "primitives": [{"attributes": {"POSITION": len(accessors) - 3,
                       "NORMAL": len(accessors) - 2}, "indices": len(accessors) - 1,
                       "material": mat_index[p["material"]]}]})
        for i, pl in enumerate(p["placements"]):
            q = pl.Rotation.Q  # (x, y, z, w)
            nodes.append({"name": f"{p['key']}#{i}", "mesh": mesh_i,
                          "translation": [pl.Base.x / 1000, pl.Base.y / 1000, pl.Base.z / 1000],
                          "rotation": [q[0], q[1], q[2], q[3]],
                          "extras": {"part": p["key"], "label": p["name"]}})
    # FreeCAD is Z-up; glTF is Y-up -> rotate the root -90 deg about X
    root = {"name": "heat_exchanger", "children": list(range(len(nodes))),
            "rotation": [-math.sqrt(0.5), 0, 0, math.sqrt(0.5)]}
    nodes.append(root)
    gltf = {"asset": {"version": "2.0", "generator": "build_model.py (FreeCAD)"},
            "scene": 0, "scenes": [{"nodes": [len(nodes) - 1]}], "nodes": nodes, "meshes": meshes,
            "materials": materials, "accessors": accessors, "bufferViews": views,
            "buffers": [{"byteLength": len(buf)}]}
    js = json.dumps(gltf, separators=(",", ":")).encode()
    js += b" " * ((4 - len(js) % 4) % 4)
    while len(buf) % 4:
        buf += b"\0"
    with open(path, "wb") as f:
        f.write(struct.pack("<III", 0x46546C67, 2, 12 + 8 + len(js) + 8 + len(buf)))
        f.write(struct.pack("<II", len(js), 0x4E4F534A) + js)
        f.write(struct.pack("<II", len(buf), 0x004E4942) + bytes(buf))


MASS_DENSITY = {"shell": 7850, "steel": 7850, "tube": 8530, "baffle": 7850, "rod": 7850,
                "gasket": 1800, "bolt": 7850, "saddle": 7850}


def bom(parts):
    rows = []
    for n, p in enumerate(parts, 1):
        m = p["shape"].Volume * 1e-9 * MASS_DENSITY[p["material"]]
        rows.append({"item": n, "key": p["key"], "name": p["name"], "qty": p["qty"], "desc": p["desc"],
                     "unit_mass_kg": round(m, 2), "total_mass_kg": round(m * p["qty"], 1)})
    return rows


def main():
    with open(os.path.join(HERE, "design.json")) as f:
        d = json.load(f)
    out = os.path.join(HERE, "out")
    os.makedirs(out, exist_ok=True)
    parts = build(d)
    for p in parts:
        assert p["shape"].isValid(), p["key"]
    rows = bom(parts)
    with open(os.path.join(out, "bom.json"), "w") as f:
        json.dump(rows, f, indent=1)
    print("dry mass approx %.0f kg" % sum(r["total_mass_kg"] for r in rows))
    write_glb(parts, os.path.join(out, "heat_exchanger.glb"))
    save_fcstd_and_step(parts, out)
    for fn in sorted(os.listdir(out)):
        print(fn, os.path.getsize(os.path.join(out, fn)) // 1024, "kB")


if __name__ == "__main__":
    main()
