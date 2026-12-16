"""
General-arrangement drawing (A2 landscape SVG) for the heat exchanger.

Views are true hidden-line projections of the FreeCAD solids (TechDraw.projectEx),
placed on a sheet with dimensions, nozzle schedule, design data, BOM and a
title block. Run after build_model.py, with FreeCAD's Python:
    freecadcmd make_drawing.py     ->  out/ga_drawing.svg
"""
import json
import math
import os
import sys
from html import escape

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.append(HERE)

import FreeCAD as App  # noqa: E402,F401
import Part  # noqa: E402
import TechDraw  # noqa: E402
from FreeCAD import Vector as V, Matrix  # noqa: E402

import build_model as bm  # noqa: E402

SHEET_W, SHEET_H = 594.0, 420.0          # A2
INK = "#1b2733"
ACC = "#0e7c86"

# view rotations: rows map world (x, y, z) -> (u, v, depth towards viewer)
ROT = {
    "front": ((1, 0, 0), (0, 0, 1), (0, -1, 0)),     # elevation, seen from -Y
    "end": ((0, -1, 0), (0, 0, 1), (-1, 0, 0)),      # from the channel end (-X)
}


def rot_matrix(name):
    r = ROT[name]
    return Matrix(r[0][0], r[0][1], r[0][2], 0, r[1][0], r[1][1], r[1][2], 0,
                  r[2][0], r[2][1], r[2][2], 0, 0, 0, 0, 1)


def uv(name, p):
    r = ROT[name]
    return (r[0][0] * p[0] + r[0][1] * p[1] + r[0][2] * p[2],
            r[1][0] * p[0] + r[1][1] * p[1] + r[1][2] * p[2])


def edges_to_polylines(comp):
    out = []
    if comp is None or comp.isNull():
        return out
    for e in comp.Edges:
        if isinstance(e.Curve, Part.Line) or e.Curve.TypeId == "Part::GeomLine":
            pts = [e.Vertexes[0].Point, e.Vertexes[-1].Point]
        else:
            pts = e.discretize(Deflection=0.4)
        out.append([(p.x, p.y) for p in pts])
    return out


class View:
    def __init__(self, name, rot, shapes, scale, box, title, hidden=False):
        self.name, self.rot, self.s, self.title = name, rot, scale, title
        comp = Part.makeCompound([s.copy() for s in shapes])
        comp = _rotated(comp, rot)
        res = TechDraw.projectEx(comp, V(0, 0, 1))
        self.vis = edges_to_polylines(res[0]) + edges_to_polylines(res[3])
        self.hid = edges_to_polylines(res[5]) + edges_to_polylines(res[8]) if hidden else []
        xs = [p[0] for pl in self.vis for p in pl]
        ys = [p[1] for pl in self.vis for p in pl]
        self.bb = (min(xs), max(xs), min(ys), max(ys))
        # centre the view in its box (x0, y0, x1, y1) on the sheet
        bx0, by0, bx1, by1 = box
        cx, cy = (bx0 + bx1) / 2, (by0 + by1) / 2
        self.ox = cx - scale * (self.bb[0] + self.bb[1]) / 2
        self.oy = cy + scale * (self.bb[2] + self.bb[3]) / 2

    def P(self, u, v):
        return self.ox + self.s * u, self.oy - self.s * v

    def W(self, p):  # world point -> sheet
        return self.P(*uv(self.rot, p))

    def svg(self):
        out = []
        for cls, pls in (("vis", self.vis), ("hid", self.hid)):
            d = []
            for pl in pls:
                pts = [self.P(*p) for p in pl]
                d.append("M" + " L".join(f"{x:.2f},{y:.2f}" for x, y in pts))
            if d:
                out.append(f'<path class="{cls}" d="{" ".join(d)}"/>')
        x0, _ = self.P(self.bb[0], 0)
        x1, _ = self.P(self.bb[1], 0)
        _, yb = self.P(0, self.bb[2])
        out.append(f'<text class="vtitle" x="{(x0 + x1) / 2:.1f}" y="{yb + 13:.1f}">{escape(self.title)}</text>')
        return "\n".join(out)


def _rotated(shape, rot):
    s = shape.copy()
    s.transformShape(rot_matrix(rot))
    return s


# ----------------------------------------------------------------------------
# annotation helpers (sheet coordinates, mm)
# ----------------------------------------------------------------------------
def arrow(x, y, ang):
    a, L, w = ang, 2.6, 0.8
    p1 = (x - L * math.cos(a) + w * math.sin(a), y - L * math.sin(a) - w * math.cos(a))
    p2 = (x - L * math.cos(a) - w * math.sin(a), y - L * math.sin(a) + w * math.cos(a))
    return f'<path class="arw" d="M{x:.2f},{y:.2f} L{p1[0]:.2f},{p1[1]:.2f} L{p2[0]:.2f},{p2[1]:.2f} Z"/>'


def dim_h(a, b, y, text, ext_from=None):
    (xa, ya), (xb, yb) = a, b
    out = []
    for x, y0 in ((xa, ya), (xb, yb)):
        y0 = ext_from if ext_from is not None else y0
        sgn = 1 if y > y0 else -1
        out.append(f'<line class="dim" x1="{x:.2f}" y1="{y0 + sgn * 1.5:.2f}" x2="{x:.2f}" y2="{y + sgn * 1.5:.2f}"/>')
    out.append(f'<line class="dim" x1="{xa:.2f}" y1="{y:.2f}" x2="{xb:.2f}" y2="{y:.2f}"/>')
    out.append(arrow(xa, y, math.pi) + arrow(xb, y, 0))
    out.append(f'<text class="dimt" x="{(xa + xb) / 2:.2f}" y="{y - 1.2:.2f}">{text}</text>')
    return "\n".join(out)


def dim_v(a, b, x, text):
    (xa, ya), (xb, yb) = a, b
    out = []
    for x0, y0 in ((xa, ya), (xb, yb)):
        sgn = 1 if x > x0 else -1
        out.append(f'<line class="dim" x1="{x0 + sgn * 1.5:.2f}" y1="{y0:.2f}" x2="{x + sgn * 1.5:.2f}" y2="{y0:.2f}"/>')
    out.append(f'<line class="dim" x1="{x:.2f}" y1="{ya:.2f}" x2="{x:.2f}" y2="{yb:.2f}"/>')
    up = ya > yb
    out.append(arrow(x, ya, math.pi / 2 if up else -math.pi / 2) + arrow(x, yb, -math.pi / 2 if up else math.pi / 2))
    ym = (ya + yb) / 2
    out.append(f'<text class="dimt" transform="translate({x - 1.2:.2f},{ym:.2f}) rotate(-90)" x="0" y="0">{text}</text>')
    return "\n".join(out)


def tag(x, y, text, lx, ly):
    return (f'<line class="lead" x1="{x:.2f}" y1="{y:.2f}" x2="{lx:.2f}" y2="{ly:.2f}"/>'
            f'<circle class="tagc" cx="{lx:.2f}" cy="{ly:.2f}" r="3.6"/>'
            f'<text class="tagt" x="{lx:.2f}" y="{ly + 1.25:.2f}">{text}</text>')


def table(x, y, cols, rows, title=None, row_h=4.6, head_h=5.2, fs="tbl"):
    """cols: list of (header, width, align)."""
    out = []
    w = sum(c[1] for c in cols)
    yy = y
    if title:
        out.append(f'<rect class="th" x="{x}" y="{yy}" width="{w}" height="{head_h}"/>'
                   f'<text class="tblh" x="{x + 2}" y="{yy + head_h - 1.5}">{escape(title)}</text>')
        yy += head_h
    xx = x
    out.append(f'<rect class="thl" x="{x}" y="{yy}" width="{w}" height="{head_h}"/>')
    for h, cw, al in cols:
        tx = xx + 1.5 if al == "l" else xx + cw / 2
        out.append(f'<text class="tblh2 {al}" x="{tx:.2f}" y="{yy + head_h - 1.5:.2f}">{escape(h)}</text>')
        xx += cw
    yy += head_h
    for r in rows:
        xx = x
        for (h, cw, al), val in zip(cols, r):
            tx = xx + 1.5 if al == "l" else xx + cw / 2
            out.append(f'<text class="{fs} {al}" x="{tx:.2f}" y="{yy + row_h - 1.3:.2f}">{escape(str(val))}</text>')
            xx += cw
        out.append(f'<line class="tl" x1="{x}" y1="{yy + row_h:.2f}" x2="{x + w}" y2="{yy + row_h:.2f}"/>')
        yy += row_h
    xx = x
    for h, cw, al in cols[:-1]:
        xx += cw
        out.append(f'<line class="tl" x1="{xx:.2f}" y1="{y + (head_h if title else 0):.2f}" x2="{xx:.2f}" y2="{yy:.2f}"/>')
    out.append(f'<rect class="tb" x="{x}" y="{y}" width="{w}" height="{yy - y:.2f}"/>')
    return "\n".join(out), yy


CSS = f"""
.vis{{fill:none;stroke:{INK};stroke-width:.28;stroke-linecap:round;stroke-linejoin:round}}
.hid{{fill:none;stroke:{INK};stroke-width:.15;stroke-dasharray:1.2 .8}}
.cl{{fill:none;stroke:{ACC};stroke-width:.15;stroke-dasharray:6 1 1 1}}
.dim,.lead{{stroke:{ACC};stroke-width:.15;fill:none}} .arw{{fill:{ACC}}}
.dimt{{font:2.5px 'DejaVu Sans',Arial,sans-serif;fill:{ACC};text-anchor:middle}}
.tagc{{fill:#fff;stroke:{ACC};stroke-width:.25}} .tagt{{font:bold 3px 'DejaVu Sans',Arial,sans-serif;fill:{ACC};text-anchor:middle}}
.vtitle{{font:bold 3.4px 'DejaVu Sans',Arial,sans-serif;fill:{INK};text-anchor:middle;letter-spacing:.2px}}
.note{{font:2.4px 'DejaVu Sans',Arial,sans-serif;fill:{INK}}}
.tbl{{font:2.25px 'DejaVu Sans',Arial,sans-serif;fill:{INK}}} .tblh{{font:bold 2.7px 'DejaVu Sans',Arial,sans-serif;fill:#fff}}
.tblh2{{font:bold 2.3px 'DejaVu Sans',Arial,sans-serif;fill:{INK}}}
.l{{text-anchor:start}} .c{{text-anchor:middle}} .r{{text-anchor:middle}}
.th{{fill:{INK}}} .thl{{fill:#e4ebef}} .tb{{fill:none;stroke:{INK};stroke-width:.35}} .tl{{stroke:{INK};stroke-width:.12}}
.frame{{fill:none;stroke:{INK};stroke-width:.7}} .frame2{{fill:none;stroke:{INK};stroke-width:.25}}
.ttl{{font:bold 5px 'DejaVu Sans',Arial,sans-serif;fill:{INK}}} .ttl2{{font:2.6px 'DejaVu Sans',Arial,sans-serif;fill:#5a6875}}
.ttl3{{font:bold 3.2px 'DejaVu Sans',Arial,sans-serif;fill:{INK}}}
.hatch{{fill:url(#hatch)}}
"""


def main():
    with open(os.path.join(HERE, "design.json")) as f:
        d = json.load(f)
    with open(os.path.join(HERE, "out", "bom.json")) as f:
        bom = json.load(f)
    g, t, mech, basis = d["geometry_mm"], d["thermal"], d["mechanical"], d["basis"]
    parts = bm.build(d)
    byk = {p["key"]: p for p in parts}
    placed = {}
    for p, i, s in bm.placed_shapes(parts):
        placed.setdefault(p["key"], []).append(s)

    internal = {"tube", "baffle", "tierod", "partition"}
    exterior = [s for k, ss in placed.items() if k not in internal for s in ss]

    S1 = 1 / 15
    elev = View("elev", "front", exterior, S1, (22, 22, 352, 128), "ELEVATION   1 : 15")
    # longitudinal section: keep the half behind the cutting plane (y >= 0)
    keep = Part.makeBox(9000, 2000, 3000, V(-1000, 0, -1500))
    sec_shapes = []
    for k, ss in placed.items():
        if k == "stud":
            continue
        for s in ss:
            bbx = s.BoundBox
            if bbx.YMin >= 0:
                sec_shapes.append(s)
            elif bbx.YMax > 0:
                sec_shapes.append(s.common(keep))
    sec = View("sec", "front", sec_shapes, S1, (22, 140, 352, 250), "SECTION A-A   1 : 15")
    end = View("end", "end", exterior, 1 / 10, (360, 22, 446, 150), "VIEW B   1 : 10")
    tsv = View("ts", "end", [byk["ts_front"]["shape"]], 1 / 5, (450, 22, 578, 150),
               "TUBESHEET LAYOUT (DETAIL C)   1 : 5")

    o = []
    o.append(f'<rect class="frame" x="10" y="10" width="{SHEET_W - 20}" height="{SHEET_H - 20}"/>')
    for v in (elev, sec, end, tsv):
        o.append(v.svg())

    # ---------------- centre lines
    Lt, Ro, Ri = g["tube_length"], g["shell_od"] / 2, g["shell_id"] / 2
    H = g["cl_height"]
    for v in (elev, sec):
        a, b = v.W((elev.bb[0] - 60, 0, 0)), v.W((elev.bb[1] + 60, 0, 0))
        o.append(f'<line class="cl" x1="{a[0]:.2f}" y1="{a[1]:.2f}" x2="{b[0]:.2f}" y2="{b[1]:.2f}"/>')
    for v, r in ((end, 340), (tsv, 320)):
        c = v.W((0, 0, 0))
        o.append(f'<line class="cl" x1="{c[0] - r * v.s:.2f}" y1="{c[1]:.2f}" x2="{c[0] + r * v.s:.2f}" y2="{c[1]:.2f}"/>')
        o.append(f'<line class="cl" x1="{c[0]:.2f}" y1="{c[1] - r * v.s:.2f}" x2="{c[0]:.2f}" y2="{c[1] + r * v.s:.2f}"/>')

    # ---------------- elevation dimensions
    x_front = elev.bb[0]                     # tip of front head
    x_rear = elev.bb[1]
    ground = -H
    yb = elev.W((0, 0, ground))[1]
    o.append(dim_h(elev.W((x_front, 0, 0)), elev.W((x_rear, 0, 0)), yb + 9,
                   f"{x_rear - x_front:.0f} OVERALL", ext_from=yb))
    o.append(dim_h(elev.W((0, 0, ground)), elev.W((Lt, 0, ground)), yb + 4.5, f"{Lt:.0f} TUBE LENGTH (TS FACES)"))
    sx = g["saddle_x"]
    ytop = elev.W((0, 0, Ro + g["nozzle_standout"]))[1]
    o.append(dim_h(elev.W((sx[0], 0, Ro)), elev.W((sx[1], 0, Ro)), ytop - 4, f"{sx[1] - sx[0]:.0f} SADDLE CRS",
                   ext_from=elev.W((0, 0, -Ro))[1]))
    o.append(dim_h(elev.W((0, 0, Ro)), elev.W((g["nozzle_shell_x_in"], 0, Ro)), ytop - 9,
                   f"{g['nozzle_shell_x_in']:.0f}", ext_from=ytop + 1))
    o.append(dim_v(elev.W((x_rear, 0, ground)), elev.W((x_rear, 0, 0)), elev.W((x_rear, 0, 0))[0] + 8,
                   f"{H:.0f} CL"))
    o.append(dim_v(elev.W((x_rear, 0, 0)), elev.W((x_rear, 0, Ro + g["nozzle_standout"])),
                   elev.W((x_rear, 0, 0))[0] + 8, f"{Ro + g['nozzle_standout']:.0f}"))
    x_noz_t = -3 - g["flange"]["len"] - (g["channel_cyl"] - g["flange"]["len"]) / 2
    # nozzle tags
    face = Ro + g["nozzle_standout"]
    for name, x, z, dx in (("N1", g["nozzle_shell_x_in"], face, 10), ("N2", g["nozzle_shell_x_out"], -face, 10),
                           ("N3", x_noz_t, -face, -10), ("N4", x_noz_t, face, -10)):
        px, py = elev.W((x, 0, z))
        o.append(tag(px, py, name, px + dx, py + (-6 if z > 0 else 6)))
    # section A-A cutting-plane marks on the end view
    c = end.W((0, 0, 0))
    for sgn in (-1, 1):
        y0 = c[1] + sgn * 36
        o.append(f'<line class="lead" style="stroke-width:.5" x1="{c[0]:.2f}" y1="{y0:.2f}" x2="{c[0]:.2f}" y2="{y0 + sgn * 6:.2f}"/>')
        o.append(f'<text class="tagt" x="{c[0] + 4:.2f}" y="{y0 + sgn * 4 + 1:.2f}">A</text>')

    # ---------------- section annotations
    bx = g["baffle_x"]
    p1 = sec.W((bx[3], 0, -Ri))
    p2 = sec.W((bx[4], 0, -Ri))
    ysec = sec.W((0, 0, -H))[1]
    o.append(dim_h(p1, p2, ysec + 5, f"{g['baffle_spacing_central']:.0f}", ext_from=p1[1]))
    o.append(f'<text class="note" x="{p2[0] + 4:.2f}" y="{ysec + 6:.2f}">{len(bx)} SEGMENTAL BAFFLES, '
             f'{100 * g["baffle_cut"]:.0f}% CUT, {g["baffle_spacing_central"]:.0f} CRS (END SPACES '
             f'{g["baffle_spacing_end"]:.0f})</text>')
    for txt, x, z, lx, lz in (("PASS PARTITION", -150, 0, -380, 520),
                              ("TUBE BUNDLE", 1900, 60, 1700, 520),
                              ("BAFFLE", bx[6], -120, bx[6] + 300, -520),
                              ("FIXED TUBESHEET", Lt - 11, -150, Lt - 400, -560)):
        a, b2 = sec.W((x, 0, z)), sec.W((lx, 0, lz))
        o.append(f'<line class="lead" x1="{a[0]:.2f}" y1="{a[1]:.2f}" x2="{b2[0]:.2f}" y2="{b2[1]:.2f}"/>'
                 f'<circle cx="{a[0]:.2f}" cy="{a[1]:.2f}" r=".5" fill="{ACC}"/>'
                 f'<text class="note" x="{b2[0] + (1 if lx > x else -1):.2f}" y="{b2[1] + (-1 if lz > 0 else 3):.2f}" '
                 f'style="text-anchor:{"start" if lx > x else "end"}">{txt}</text>')

    # ---------------- end view dims
    o.append(dim_h(end.W((0, 0.5 * g["flange"]["od"], -H)), end.W((0, -0.5 * g["flange"]["od"], -H)),
                   end.W((0, 0, -H))[1] + 6, f"Ø{g['flange']['od']:.0f} FLG", ext_from=end.W((0, 0, 0))[1]))

    # ---------------- tubesheet detail annotations
    cts = tsv.W((0, 0, 0))
    otl = g["shell_id"] - 15
    o.append(f'<circle class="hid" cx="{cts[0]:.2f}" cy="{cts[1]:.2f}" r="{otl / 2 * tsv.s:.2f}"/>')
    o.append(f'<circle class="cl" cx="{cts[0]:.2f}" cy="{cts[1]:.2f}" r="{Ri * tsv.s:.2f}"/>')
    for y, z in g["tie_rods_yz"]:
        px, py = tsv.W((0, y, z))
        o.append(f'<circle cx="{px:.2f}" cy="{py:.2f}" r="{1.9:.2f}" fill="{ACC}" fill-opacity=".85"/>')
    pr = g["tie_rods_yz"][0]
    a = tsv.W((0, pr[0], pr[1]))
    o.append(f'<line class="lead" x1="{a[0]:.2f}" y1="{a[1]:.2f}" x2="{a[0] - 8:.2f}" y2="{a[1] - 20:.2f}"/>'
             f'<text class="note" x="{a[0] - 9:.2f}" y="{a[1] - 21:.2f}" style="text-anchor:end">'
             f'{len(g["tie_rods_yz"])} TIE RODS Ø{g["tie_rod_d"]}</text>')
    o.append(f'<text class="note" x="{cts[0]:.2f}" y="{tsv.W((0, 0, -320))[1] + 13:.2f}" style="text-anchor:middle">'
             f'{g["n_tubes"]} HOLES Ø{g["tube_od"]} ON {g["tube_pitch"]:.2f} Δ PITCH (30°), '
             f'OTL Ø{otl:.0f}, PASS LANE {g["lane_cc"]:.0f} C/C</text>')
    o.append(f'<text class="note" x="{cts[0]:.2f}" y="{tsv.W((0, 0, -320))[1] + 16.5:.2f}" style="text-anchor:middle">'
             f'{g["flange"]["n"]} BOLT HOLES Ø{g["flange"]["hole"]} ON Ø{g["flange"]["bc"]} BC, '
             f'TS THK {g["tubesheet_t"]}</text>')
    o.append(f'<text class="note" x="{cts[0] + 2:.2f}" y="{cts[1] - 2:.2f}" style="font-size:2px">PASS 2</text>')
    o.append(f'<text class="note" x="{cts[0] + 2:.2f}" y="{cts[1] + 3.6:.2f}" style="font-size:2px">PASS 1</text>')

    # ---------------- tables
    tables_y = 262
    nz = [
        ("N1", "Methanol in (shell)", f"{g['nozzle_shell_nps']}\"", "150# WN RF", "Top"),
        ("N2", "Methanol out (shell)", f"{g['nozzle_shell_nps']}\"", "150# WN RF", "Bottom"),
        ("N3", "Cooling water in", f"{g['nozzle_tube_nps']}\"", "150# WN RF", "Bottom"),
        ("N4", "Cooling water out", f"{g['nozzle_tube_nps']}\"", "150# WN RF", "Top"),
    ]
    s1, y_end = table(22, tables_y, [("MARK", 10, "c"), ("SERVICE", 34, "l"), ("SIZE", 10, "c"),
                                     ("RATING", 20, "c"), ("POSN", 12, "c")], nz, "NOZZLE SCHEDULE")
    o.append(s1)
    dd = [
        ("TEMA type / size", f"{basis['tema_type']} {round(g['shell_id'] / 25.4)}-{round(Lt / 25.4)}", "", ""),
        ("Fluid", basis["hot"]["name"], basis["cold"]["name"], ""),
        ("Flow, kg/s", f"{basis['hot']['m']:.2f}", f"{t['m_cold_kg_s']:.2f}", ""),
        ("Temp in / out, °C", f"{basis['hot']['T_in']:.0f} / {basis['hot']['T_out']:.0f}",
         f"{basis['cold']['T_in']:.0f} / {basis['cold']['T_out']:.0f}", ""),
        ("Velocity, m/s", f"{t['u_shell_m_s']:.2f}", f"{t['u_tube_m_s']:.2f}", ""),
        ("Pressure drop, kPa", f"{t['dP_shell_kPa']:.1f}", f"{t['dP_tube_kPa']:.1f}", ""),
        ("Fouling, m²K/W", f"{basis['hot']['R_fouling']}", f"{basis['cold']['R_fouling']}", ""),
        ("Design P / T", f"{basis['design']['P_shell_MPa'] * 10:.0f} barg / {basis['design']['T_C']:.0f} °C",
         f"{basis['design']['P_tube_MPa'] * 10:.0f} barg / {basis['design']['T_C']:.0f} °C", ""),
        ("Corrosion allowance", f"{basis['design']['corrosion_allowance_mm']:.0f} mm", "0 (brass)", ""),
        ("Passes", "1", f"{g['n_passes']}", ""),
    ]
    dd = [r[:3] for r in dd]
    s2, y2 = table(116, tables_y, [("", 32, "l"), ("SHELL SIDE", 28, "c"), ("TUBE SIDE", 28, "c")], dd,
                   "DESIGN DATA")
    o.append(s2)
    perf = [
        ("Duty", f"{t['Q_kW']:.0f} kW"),
        ("LMTD / Ft", f"{t['LMTD_K']:.1f} K / {t['Ft']:.3f}"),
        ("h shell / h tube", f"{t['ho']:.0f} / {t['hi']:.0f} W/m²K"),
        ("U (clean+fouled)", f"{t['U_calc']:.0f} W/m²K"),
        ("Area req / installed", f"{t['A_required_m2']:.1f} / {t['A_actual_m2']:.1f} m²"),
        ("Overdesign", f"{t['overdesign_pct']:.1f} %"),
        ("Shell t req / used", f"{mech['shell_req_t_mm']:.1f} / {mech['shell_t_mm']} mm"),
        ("Tubesheet t", f"{mech['tubesheet_t_mm']} mm (TEMA)"),
        ("Dry mass (approx.)", f"{sum(r['total_mass_kg'] for r in bom):.0f} kg"),
    ]
    s3, y3 = table(210, tables_y, [("", 32, "l"), ("", 38, "c")], perf, "THERMAL / MECHANICAL")
    o.append(s3)
    notes = [
        "NOTES",
        "1. Dimensions in mm. Views are hidden-line projections of the FreeCAD model.",
        "2. Design generated by sizing.py (Kern / Gnielinski, ASME VIII-1 UG-27, TEMA RCB-7).",
        "3. Tubes expanded into tubesheets; tubesheets welded to shell (fixed, TEMA BEM).",
        "4. Body and nozzle flanges ASME B16.5 Class 150 nominal dimensions.",
        "5. Sliding saddle has slotted anchor holes for thermal growth.",
        "6. Portfolio design study. Not for fabrication.",
    ]
    for i, n in enumerate(notes):
        o.append(f'<text class="note" x="22" y="{max(y_end, y2, y3) + 8 + i * 3.6:.2f}" '
                 f'style="{"font-weight:bold" if i == 0 else ""}">{escape(n)}</text>')

    # BOM
    rows = [(r["item"], r["qty"], r["name"], r["desc"][:66], f"{r['total_mass_kg']:.0f}") for r in bom]
    sb, yb2 = table(360, 168, [("ITEM", 8, "c"), ("QTY", 8, "c"), ("PART", 46, "l"), ("DESCRIPTION / MATERIAL", 98, "l"),
                               ("kg", 10, "c")], rows, "BILL OF MATERIALS", row_h=4.15, fs="tbl")
    o.append(sb.replace('class="tbl', 'style="font-size:2.05px" class="tbl'))

    # title block
    tx, ty, tw, th = 360, 352, 224, 58
    o.append(f'<rect class="frame2" x="{tx}" y="{ty}" width="{tw}" height="{th}"/>')
    o.append(f'<rect x="{tx}" y="{ty}" width="4" height="{th}" fill="{ACC}"/>')
    o.append(f'<text class="ttl" x="{tx + 9}" y="{ty + 10}">SHELL &amp; TUBE HEAT EXCHANGER</text>')
    o.append(f'<text class="ttl3" x="{tx + 9}" y="{ty + 16}">{escape(basis["service"].upper())} · TEMA '
             f'{basis["tema_type"]} {round(g["shell_id"] / 25.4)}-{round(Lt / 25.4)} · '
             f'{t["Q_kW"]:.0f} kW · {g["n_tubes"]} TUBES</text>')
    o.append(f'<line class="tl" x1="{tx}" y1="{ty + 21}" x2="{tx + tw}" y2="{ty + 21}"/>')
    cells = [("DRAWING", "GA-HX-001  General arrangement"), ("OWNER", "Jesse Igberase · Chemical Engineering, Dalhousie"),
             ("GENERATED", "make_drawing.py · FreeCAD 1.0.2 (headless)"), ("SHEET", "A2 · 1 of 1 · REV A"),
             ("PROJECTION", "Third angle"), ("UNITS", "mm")]
    for i, (k, v) in enumerate(cells):
        cx = tx + 9 + (i % 2) * 112
        cy = ty + 27 + (i // 2) * 10
        o.append(f'<text class="ttl2" x="{cx}" y="{cy}">{k}</text><text class="tbl" style="font-size:2.9px" '
                 f'x="{cx}" y="{cy + 4.2}">{escape(v)}</text>')

    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{SHEET_W}mm" height="{SHEET_H}mm" '
           f'viewBox="0 0 {SHEET_W} {SHEET_H}"><style>{CSS}</style>'
           f'<rect width="{SHEET_W}" height="{SHEET_H}" fill="#fff"/>' + "\n".join(o) + "</svg>")
    path = os.path.join(HERE, "out", "ga_drawing.svg")
    with open(path, "w") as f:
        f.write(svg)
    print("wrote", path, len(svg) // 1024, "kB")


if __name__ == "__main__":
    main()
