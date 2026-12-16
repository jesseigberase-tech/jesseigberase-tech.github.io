"""
Thermal + mechanical sizing for a TEMA BEM shell-and-tube methanol cooler.

This script is the "design" half of the project. It sizes the exchanger from a
process duty and writes every dimension the CAD model needs to design.json, so
the 3D model, drawing and renders are all driven by the same numbers.

Method (textbook, hand-calc level):
  * Duty, LMTD and the 1-2 F-correction factor
  * Assume U, get area, pick the smallest standard shell whose tube layout fits
  * Tube side h: Gnielinski;  shell side h: Kern's method
  * Recalculate U with fouling + wall resistance and iterate until it converges
  * Pressure drops (tube: Darcy + return losses; shell: Kern/Sinnott form)
  * Nozzles sized for liquid velocity <= 2 m/s
  * Shell / head thickness from ASME VIII-1 UG-27 / UG-32, tubesheet from the
    TEMA RCB-7.132 bending formula

Pure Python 3, no dependencies:  python sizing.py  ->  design.json
All units SI (m, kg, s, W, Pa) unless the name says otherwise (_mm, _kPa ...).
"""
import json
import math
import os

# --------------------------------------------------------------------------
# 1. Design basis (edit these)
# --------------------------------------------------------------------------
BASIS = {
    "service": "Methanol product cooler",
    "tema_type": "BEM",          # bonnet front, 1-pass shell, bonnet rear (fixed tubesheets)
    "hot": {   # shell side
        "name": "Methanol",
        "m": 18000 / 3600,       # kg/s
        "T_in": 95.0, "T_out": 40.0,
        # properties at mean temperature (67.5 C), liquid methanol
        "rho": 750.0, "cp": 2840.0, "mu": 0.34e-3, "k": 0.19,
        "R_fouling": 0.0002,     # m2K/W, light organic
    },
    "cold": {  # tube side
        "name": "Cooling water",
        "T_in": 25.0, "T_out": 35.0,
        # properties at mean temperature (32.5 C)
        "rho": 995.0, "cp": 4180.0, "mu": 0.77e-3, "k": 0.62,
        "R_fouling": 0.0002,     # m2K/W, treated cooling tower water
    },
    "tube": {
        "od": 19.05e-3, "bwg": 14, "wall": 2.11e-3,
        "length": 3.658,         # 12 ft
        "pitch_ratio": 1.25, "layout": "triangular 30 deg",
        "material": "Admiralty brass (SB-111 C44300)", "k_wall": 111.0,
    },
    "passes": 2,
    "baffle_cut": 0.25,
    "baffle_spacing_ratio": 0.4,  # central baffle spacing / shell ID
    "U_guess": 600.0,             # W/m2K, organic solvent vs water
    "design": {
        "P_shell_MPa": 1.0, "P_tube_MPa": 1.0, "T_C": 120.0,
        "corrosion_allowance_mm": 3.0,
        "S_pipe_MPa": 118.0,      # SA-106 Gr B at 120 C
        "S_plate_MPa": 138.0,     # SA-516 Gr 70 at 120 C
        "E_joint": 1.0,           # seamless pipe
    },
    "limits": {"dP_tube_kPa": 70.0, "dP_shell_kPa": 70.0},
}

# Standard pipe used for shell / channels: NPS -> (OD mm, STD wall mm)
SHELL_PIPE = {8: (219.1, 8.18), 10: (273.1, 9.27), 12: (323.9, 9.53), 14: (355.6, 9.53),
              16: (406.4, 9.53), 18: (457.0, 9.53), 20: (508.0, 9.53), 24: (610.0, 9.53)}
# Nozzle pipe, Sch 40: NPS -> (OD mm, wall mm)
NOZZLE_PIPE = {1: (33.4, 3.38), 1.5: (48.3, 3.68), 2: (60.3, 3.91), 3: (88.9, 5.49),
               4: (114.3, 6.02), 6: (168.3, 7.11), 8: (219.1, 8.18), 10: (273.1, 9.27)}
# ASME B16.5 Class 150 weld-neck flange (nominal, mm):
# NPS -> (OD, thickness, bolt circle, n bolts, hole dia, hub dia at base, length through hub)
B165_150 = {
    1: (108.0, 14.2, 79.4, 4, 15.9, 49.3, 55.6),
    1.5: (127.0, 17.5, 98.4, 4, 15.9, 65.0, 61.9),
    2: (152.4, 19.1, 120.7, 4, 19.1, 77.7, 63.5),
    3: (190.5, 23.9, 152.4, 4, 19.1, 108.0, 69.9),
    4: (228.6, 23.9, 190.5, 8, 19.1, 134.9, 76.2),
    6: (279.4, 25.4, 241.3, 8, 22.2, 192.0, 88.9),
    8: (342.9, 28.6, 298.5, 8, 22.2, 246.1, 101.6),
    10: (406.4, 30.2, 362.0, 12, 25.4, 304.8, 101.6),
    12: (482.6, 31.8, 431.8, 12, 25.4, 365.3, 114.3),
    14: (533.4, 35.1, 476.3, 12, 28.6, 400.1, 127.0),
    16: (596.9, 36.6, 539.8, 16, 28.6, 457.2, 127.0),
    18: (635.0, 39.6, 577.9, 16, 31.8, 505.0, 139.7),
    20: (698.5, 42.9, 635.0, 20, 31.8, 558.8, 144.5),
    24: (812.8, 47.8, 749.3, 20, 34.9, 663.4, 152.4),
}
PLATE_MM = [16, 19, 22, 25, 28, 32, 38, 44, 50, 56, 63]


# --------------------------------------------------------------------------
# 2. Helpers
# --------------------------------------------------------------------------
def lmtd(dt1, dt2):
    return (dt1 - dt2) / math.log(dt1 / dt2) if abs(dt1 - dt2) > 1e-9 else dt1


def ft_1_2(R, P):
    """F correction for 1 shell pass, 2 (or any even) tube passes."""
    s = math.sqrt(R * R + 1)
    num = s * math.log((1 - P) / (1 - R * P))
    den = (R - 1) * math.log((2 - P * (R + 1 - s)) / (2 - P * (R + 1 + s)))
    return num / den


def tube_layout(shell_id, do, pitch, lane_cc, clearance=15e-3):
    """Triangular (30 deg) layout with a horizontal pass-partition lane.
    Returns tube centre list [(y, z)] in metres, coordinate origin on shell axis."""
    otl = shell_id - clearance             # outer tube limit (diametral clearance)
    r_max = otl / 2 - do / 2
    dz = pitch * math.sin(math.radians(60))
    tubes = []
    for side in (1, -1):
        k = 0
        while True:
            z = side * (lane_cc / 2 + k * dz)
            if abs(z) > r_max:
                break
            off = 0.0 if k % 2 == 0 else pitch / 2
            i = 0
            while True:
                y = off + i * pitch
                if y * y + z * z > r_max ** 2:
                    break
                tubes.append((y, z))
                if y > 1e-12:
                    tubes.append((-y, z))
                i += 1
            k += 1
    return tubes


def pick_tie_rods(tubes, shell_id, n_rods):
    """Replace outermost tubes in the baffle overlap (non-window) zone with tie rods."""
    first = min(abs(z) for _, z in tubes)
    targets = [0.19 * shell_id, -0.19 * shell_id]
    if n_rods >= 8:
        targets += [first, -first]
    rods = []
    for zt in targets:
        row_z = min({z for _, z in tubes}, key=lambda z: abs(z - zt))
        for side in (1, -1):
            cand = [t for t in tubes if abs(t[1] - row_z) < 1e-9 and t[0] * side > 0]
            rods.append(max(cand, key=lambda t: abs(t[0])))
    rods = list(dict.fromkeys(rods))
    return [t for t in tubes if t not in rods], rods


def gnielinski(Re, Pr):
    f = (0.79 * math.log(Re) - 1.64) ** -2
    return (f / 8) * (Re - 1000) * Pr / (1 + 12.7 * math.sqrt(f / 8) * (Pr ** (2 / 3) - 1)), f


def nozzle_for(vol_flow, v_max=2.0):
    for nps, (od, w) in NOZZLE_PIPE.items():
        di = (od - 2 * w) / 1000
        v = vol_flow / (math.pi * di ** 2 / 4)
        if v <= v_max:
            return nps, v
    raise ValueError("flow too large for nozzle table")


def round_plate(t_mm):
    return next(p for p in PLATE_MM if p >= t_mm)


# --------------------------------------------------------------------------
# 3. Sizing
# --------------------------------------------------------------------------
def size(b=BASIS):
    h, c, tb = b["hot"], b["cold"], b["tube"]
    Q = h["m"] * h["cp"] * (h["T_in"] - h["T_out"])
    c["m"] = Q / (c["cp"] * (c["T_out"] - c["T_in"]))
    dTlm = lmtd(h["T_in"] - c["T_out"], h["T_out"] - c["T_in"])
    R = (h["T_in"] - h["T_out"]) / (c["T_out"] - c["T_in"])
    P = (c["T_out"] - c["T_in"]) / (h["T_in"] - c["T_in"])
    Ft = ft_1_2(R, P)

    do, L = tb["od"], tb["length"]
    di = do - 2 * tb["wall"]
    pt = tb["pitch_ratio"] * do
    lane_cc = do + 22e-3                    # partition lane, centre-to-centre
    U = b["U_guess"]
    history = []
    for it in range(30):
        A_req = Q / (U * Ft * dTlm)
        # tubes pass through both tubesheets; effective length excludes them
        ts_guess = 25e-3
        A_tube = math.pi * do * (L - 2 * ts_guess)
        Nt_req = A_req / A_tube
        for nps, (od, w) in SHELL_PIPE.items():
            Ds = (od - 2 * w) / 1000
            layout = tube_layout(Ds, do, pt, lane_cc)
            n_rods = 8 if Ds >= 0.381 else 4
            tubes, rods = pick_tie_rods(layout, Ds, n_rods)
            if len(tubes) >= Nt_req:
                break
        Nt = len(tubes)
        # ---- tube side
        Np = b["passes"]
        a_flow = Nt / Np * math.pi * di ** 2 / 4
        ut = c["m"] / c["rho"] / a_flow
        Re_t = c["rho"] * ut * di / c["mu"]
        Pr_t = c["cp"] * c["mu"] / c["k"]
        Nu_t, f_t = gnielinski(Re_t, Pr_t)
        hi = Nu_t * c["k"] / di
        # ---- shell side (Kern)
        lB = max(b["baffle_spacing_ratio"] * Ds, 0.2 * Ds, 50e-3)
        As = (pt - do) * Ds * lB / pt
        Gs = h["m"] / As
        de = 1.10 / do * (pt ** 2 - 0.917 * do ** 2)
        Re_s = Gs * de / h["mu"]
        Pr_s = h["cp"] * h["mu"] / h["k"]
        Nu_s = 0.36 * Re_s ** 0.55 * Pr_s ** (1 / 3)
        ho = Nu_s * h["k"] / de
        # ---- overall U (based on tube OD)
        Rw = do * math.log(do / di) / (2 * tb["k_wall"])
        inv_U = 1 / ho + h["R_fouling"] + Rw + (do / di) * (c["R_fouling"] + 1 / hi)
        U_calc = 1 / inv_U
        history.append({"iter": it + 1, "U_assumed": round(U, 1), "U_calc": round(U_calc, 1),
                        "shell_NPS": nps, "Nt": Nt})
        if abs(U_calc - U) / U < 0.01:
            break
        U = 0.5 * U + 0.5 * U_calc          # damped update

    # ---- mechanical
    d = b["design"]
    CA = d["corrosion_allowance_mm"]
    shell_od_mm, shell_w_mm = SHELL_PIPE[nps]
    Ri = (shell_od_mm - 2 * shell_w_mm) / 2
    t_shell_req = d["P_shell_MPa"] * Ri / (d["S_pipe_MPa"] * d["E_joint"] - 0.6 * d["P_shell_MPa"]) + CA
    t_shell_req_mill = t_shell_req / 0.875
    t_head_req = d["P_tube_MPa"] * 2 * Ri / (2 * d["S_plate_MPa"] - 0.2 * d["P_tube_MPa"]) + CA
    eta = 1 - 0.907 / tb["pitch_ratio"] ** 2
    P_ts = max(d["P_shell_MPa"], d["P_tube_MPa"])
    t_ts_bend = 1.0 * (2 * Ri) / 3 * math.sqrt(P_ts / (eta * d["S_plate_MPa"]))
    t_ts = round_plate(max(t_ts_bend + CA, do * 1000))
    head_t = round_plate(max(t_head_req, shell_w_mm)) if t_head_req > shell_w_mm else shell_w_mm

    # ---- geometry along the axis
    ts = t_ts / 1000
    Ls_inside = L - 2 * ts                     # between tubesheet inner faces
    A_actual = Nt * math.pi * do * Ls_inside
    U_req = Q / (A_actual * Ft * dTlm)
    overdesign = U_calc / U_req - 1

    nz_shell, v_ns = nozzle_for(h["m"] / h["rho"])
    nz_tube, v_nt = nozzle_for(c["m"] / c["rho"])
    nz_shell_od = NOZZLE_PIPE[nz_shell][0] / 1000
    nz_tube_flange_od = B165_150[nz_tube][0] / 1000
    # end baffle spaces must leave room for the shell nozzles
    lB_end = max(lB, nz_shell_od + 0.15)
    Nb = max(2, round((Ls_inside - 2 * lB_end) / lB) + 1)
    lB_c = (Ls_inside - 2 * lB_end) / (Nb - 1)
    baffle_x = [ts + lB_end + i * lB_c for i in range(Nb)]   # from front tubesheet outer face

    # pressure drops
    dP_t = Np * (f_t * L / di + 2.5) * c["rho"] * ut ** 2 / 2
    us = Gs / h["rho"]
    jf = 0.25 * Re_s ** -0.184                 # power-law fit, 25 % cut segmental baffles
    dP_s = 8 * jf * (Ds / de) * (Ls_inside / lB_c) * h["rho"] * us ** 2 / 2
    # nozzle losses (~1 velocity head in, 0.5 out)
    dP_s += 1.5 * h["rho"] * v_ns ** 2 / 2
    dP_t += 1.5 * c["rho"] * v_nt ** 2 / 2

    # impingement check (TEMA RCB-4.6: plate needed above rho*v^2 = 2230 kg/m s^2 for liquids)
    rho_v2_inlet = h["rho"] * v_ns ** 2
    # differential thermal expansion, fixed tubesheets (installed at 20 C)
    T_hot_m = (h["T_in"] + h["T_out"]) / 2
    T_cold_m = (c["T_in"] + c["T_out"]) / 2
    T_tube_wall = T_cold_m + (T_hot_m - T_cold_m) * (1 / hi) / (1 / hi + 1 / ho)
    alpha_cs, alpha_brass = 12.0e-6, 20.2e-6
    dL_shell = alpha_cs * (T_hot_m - 20) * L
    dL_tube = alpha_brass * (T_tube_wall - 20) * L
    fl = B165_150[nps]
    channel_cyl = max(nz_tube_flange_od + 0.12, 0.35 * Ds)

    out = {
        "basis": b,
        "thermal": {
            "Q_kW": Q / 1e3, "m_cold_kg_s": c["m"], "LMTD_K": dTlm, "R": R, "P": P, "Ft": Ft,
            "U_assumed_final": U, "U_calc": U_calc, "U_required": U_req,
            "overdesign_pct": 100 * overdesign,
            "A_required_m2": Q / (U_calc * Ft * dTlm), "A_actual_m2": A_actual,
            "hi": hi, "ho": ho, "Re_tube": Re_t, "Re_shell": Re_s, "Pr_tube": Pr_t, "Pr_shell": Pr_s,
            "u_tube_m_s": ut, "u_shell_m_s": us,
            "dP_tube_kPa": dP_t / 1e3, "dP_shell_kPa": dP_s / 1e3,
            "resistances_m2K_W": {"shell film": 1 / ho, "shell fouling": h["R_fouling"],
                                   "tube wall": Rw, "tube fouling": do / di * c["R_fouling"],
                                   "tube film": do / di / hi},
            "iterations": history,
        },
        "mechanical": {
            "shell_req_t_mm": t_shell_req_mill, "shell_t_mm": shell_w_mm,
            "head_req_t_mm": t_head_req, "head_t_mm": head_t,
            "tubesheet_bending_t_mm": t_ts_bend,
            "rho_v2_shell_inlet": rho_v2_inlet, "impingement_plate_required": rho_v2_inlet > 2230,
            "T_shell_metal_C": T_hot_m, "T_tube_metal_C": T_tube_wall,
            "dL_shell_mm": dL_shell * 1000, "dL_tube_mm": dL_tube * 1000,
            "dL_differential_mm": (dL_tube - dL_shell) * 1000, "tubesheet_t_mm": t_ts, "eta": eta,
        },
        "geometry_mm": {
            "shell_nps": nps, "shell_od": shell_od_mm, "shell_wall": shell_w_mm,
            "shell_id": shell_od_mm - 2 * shell_w_mm,
            "tube_od": do * 1000, "tube_id": di * 1000, "tube_length": L * 1000,
            "tube_pitch": pt * 1000, "lane_cc": lane_cc * 1000,
            "n_tubes": Nt, "n_passes": Np,
            "tubes_yz": [[round(y * 1000, 3), round(z * 1000, 3)] for y, z in tubes],
            "tie_rods_yz": [[round(y * 1000, 3), round(z * 1000, 3)] for y, z in rods],
            "tie_rod_d": 9.5,
            "tubesheet_t": t_ts,
            "baffle_t": 6.0 if Ds < 0.6 else 9.5,
            "baffle_cut": b["baffle_cut"], "baffle_od": (shell_od_mm - 2 * shell_w_mm) - 3.2,
            "baffle_x": [round(x * 1000, 2) for x in baffle_x],
            "baffle_spacing_central": lB_c * 1000, "baffle_spacing_end": lB_end * 1000,
            "flange": dict(zip(["od", "t", "bc", "n", "hole", "hub", "len"], fl)),
            "channel_cyl": channel_cyl * 1000, "rear_cyl": 150.0,
            "head_t": head_t, "partition_t": 9.5,
            "nozzle_shell_nps": nz_shell, "nozzle_tube_nps": nz_tube,
            "nozzle_shell_pipe": NOZZLE_PIPE[nz_shell], "nozzle_tube_pipe": NOZZLE_PIPE[nz_tube],
            "nozzle_shell_flange": dict(zip(["od", "t", "bc", "n", "hole", "hub", "len"], B165_150[nz_shell])),
            "nozzle_tube_flange": dict(zip(["od", "t", "bc", "n", "hole", "hub", "len"], B165_150[nz_tube])),
            "nozzle_standout": 200.0,
            "nozzle_shell_x_in": (L - ts - lB_end / 2) * 1000,   # hot inlet, top, rear end
            "nozzle_shell_x_out": (ts + lB_end / 2) * 1000,      # outlet, bottom, front end
            "v_nozzle_shell": v_ns, "v_nozzle_tube": v_nt,
            "saddle_x": [round(0.2 * L * 1000), round(0.8 * L * 1000)],
        },
    }
    g = out["geometry_mm"]
    g["cl_height"] = round(g["shell_od"] / 2 + g["nozzle_standout"] + 250, -1)
    return out


def report(d):
    t, m, g = d["thermal"], d["mechanical"], d["geometry_mm"]
    b = d["basis"]
    lines = [
        f"{b['service']} - TEMA {b['tema_type']}",
        f"Duty Q = {t['Q_kW']:.0f} kW, cooling water {t['m_cold_kg_s']:.2f} kg/s",
        f"LMTD = {t['LMTD_K']:.2f} K, R = {t['R']:.2f}, P = {t['P']:.3f}, Ft = {t['Ft']:.3f}",
        f"hi = {t['hi']:.0f}, ho = {t['ho']:.0f} W/m2K -> U = {t['U_calc']:.0f} W/m2K",
        f"Area: required {t['A_required_m2']:.1f} m2, installed {t['A_actual_m2']:.1f} m2 "
        f"({t['overdesign_pct']:+.1f} % overdesign)",
        f"Shell NPS {g['shell_nps']} (ID {g['shell_id']:.1f} mm), {g['n_tubes']} tubes "
        f"{g['tube_od']} mm x {g['tube_length']:.0f} mm, {g['n_passes']} passes",
        f"Tube velocity {t['u_tube_m_s']:.2f} m/s (Re {t['Re_tube']:.0f}), "
        f"shell velocity {t['u_shell_m_s']:.2f} m/s (Re {t['Re_shell']:.0f})",
        f"dP tube {t['dP_tube_kPa']:.1f} kPa, dP shell {t['dP_shell_kPa']:.1f} kPa",
        f"{len(g['baffle_x'])} baffles, central spacing {g['baffle_spacing_central']:.0f} mm",
        f"Nozzles: shell NPS {g['nozzle_shell_nps']} ({g['v_nozzle_shell']:.2f} m/s), "
        f"tube NPS {g['nozzle_tube_nps']} ({g['v_nozzle_tube']:.2f} m/s)",
        f"Shell wall req {m['shell_req_t_mm']:.2f} mm (incl. CA, mill tol) vs {m['shell_t_mm']} mm STD",
        f"Tubesheet {m['tubesheet_t_mm']} mm (bending {m['tubesheet_bending_t_mm']:.1f} mm + CA)",
        f"Shell inlet rho.v2 = {m['rho_v2_shell_inlet']:.0f} kg/m.s2 -> impingement plate "
        f"{'REQUIRED' if m['impingement_plate_required'] else 'not required'} (limit 2230)",
        f"Differential expansion tube - shell = {m['dL_differential_mm']:+.2f} mm "
        f"(shell metal {m['T_shell_metal_C']:.0f} C, tube metal {m['T_tube_metal_C']:.0f} C)",
    ]
    return "\n".join(lines)


if __name__ == "__main__":
    d = size()
    here = os.path.dirname(os.path.abspath(__file__))
    with open(os.path.join(here, "design.json"), "w") as f:
        json.dump(d, f, indent=1)
    print(report(d))
