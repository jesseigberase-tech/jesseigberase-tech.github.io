"""Analysis for the benchtop alkaline electrolysis cell.

Usage:
    python analysis.py faraday run1.csv [run2.csv ...]   # Test 1: Faradaic efficiency
    python analysis.py polar  polar1.csv --area 10        # Test 2-5: polarisation fit

CSV columns (see data-template.csv):
    run_id, time_min, current_A, voltage_V, temp_C, pressure_kPa,
    h2_mL, o2_mL, head_h2_cm, head_o2_cm, notes

Needs numpy. matplotlib is optional (plots are saved as PNG if it is installed).
"""
import argparse
import csv
import math

import numpy as np

F = 96485.33          # C/mol
R = 8.314             # J/(mol K)
RHO_KOH10 = 1090.0    # kg/m3, 10 wt% KOH at ~20 C
G = 9.81              # m/s2
WATER_ACTIVITY = 0.93 # vapour pressure over 10 wt% KOH relative to pure water
V_TN = 1.481          # thermoneutral voltage, V (HHV basis)
KWH_PER_KG_PER_V = 2 * F / 2.016e-3 / 3.6e6  # 26.6 kWh/kg per volt


def p_sat_kpa(t_c):
    """Water vapour pressure (kPa), Antoine equation, valid 1-100 C."""
    return 0.133322 * 10 ** (8.07131 - 1730.63 / (233.426 + t_c))


def read_rows(path):
    with open(path, newline="") as f:
        rows = [r for r in csv.DictReader(f) if r.get("time_min")]
    num = lambda r, k, d=0.0: float(r[k]) if r.get(k) not in (None, "") else d
    return [{k: num(r, k) for k in
             ("time_min", "current_A", "voltage_V", "temp_C", "pressure_kPa",
              "h2_mL", "o2_mL", "head_h2_cm", "head_o2_cm")} for r in rows]


def moles(vol_ml, p_atm_kpa, t_c, head_cm):
    """Moles of dry gas in a cylinder collected over electrolyte."""
    p_gas = (p_atm_kpa - WATER_ACTIVITY * p_sat_kpa(t_c)) * 1000 - RHO_KOH10 * G * head_cm / 100
    return p_gas * vol_ml * 1e-6 / (R * (t_c + 273.15))


def faraday(paths, skip_min):
    print(f"{'file':28s} {'I (A)':>6s} {'eta_F H2':>9s} {'eta_F O2':>9s} {'H2:O2':>6s} {'V avg':>6s} {'kWh/kg':>7s}")
    for path in paths:
        rows = [r for r in read_rows(path) if r["time_min"] >= skip_min]
        t = np.array([r["time_min"] * 60 for r in rows])
        I = np.mean([r["current_A"] for r in rows])
        n_h2 = np.array([moles(r["h2_mL"], r["pressure_kPa"], r["temp_C"], r["head_h2_cm"]) for r in rows])
        n_o2 = np.array([moles(r["o2_mL"], r["pressure_kPa"], r["temp_C"], r["head_o2_cm"]) for r in rows])
        rate_h2 = np.polyfit(t, n_h2, 1)[0]   # mol/s
        rate_o2 = np.polyfit(t, n_o2, 1)[0]
        eta_h2 = rate_h2 / (I / (2 * F))
        eta_o2 = rate_o2 / (I / (4 * F))
        v = np.mean([r["voltage_V"] for r in rows])
        print(f"{path[-28:]:28s} {I:6.3f} {eta_h2:9.1%} {eta_o2:9.1%} {rate_h2 / rate_o2:6.2f} "
              f"{v:6.2f} {KWH_PER_KG_PER_V * v / eta_h2:7.1f}")


def polar(path, area_cm2):
    rows = read_rows(path)
    I = np.array([r["current_A"] for r in rows])
    V = np.array([r["voltage_V"] for r in rows])
    keep = I > 0
    I, V = I[keep], V[keep]
    j = I / area_cm2 * 1000  # mA/cm2
    # V = E0 + b*log10(j) + R*I  -> linear least squares
    A = np.column_stack([np.ones_like(j), np.log10(j), I])
    (E0, b, Rohm), *_ = np.linalg.lstsq(A, V, rcond=None)
    fit = A @ np.array([E0, b, Rohm])
    r2 = 1 - np.sum((V - fit) ** 2) / np.sum((V - V.mean()) ** 2)
    print(f"E0 = {E0:.3f} V (at 1 mA/cm2), Tafel slope b = {b * 1000:.0f} mV/decade, "
          f"R = {Rohm:.3f} ohm, R^2 = {r2:.4f}")
    print(f"{'I (A)':>6s} {'V':>6s} {'fit':>6s} {'IR (V)':>7s} {'eta_V':>6s}")
    for i, v, f_ in zip(I, V, fit):
        print(f"{i:6.3f} {v:6.3f} {f_:6.3f} {i * Rohm:7.3f} {V_TN / v:6.1%}")
    try:
        import matplotlib.pyplot as plt
        xs = np.linspace(I.min(), I.max(), 200)
        plt.plot(I, V, "o", label="measured")
        plt.plot(xs, E0 + b * np.log10(xs / area_cm2 * 1000) + Rohm * xs, "-", label="fit")
        plt.axhline(V_TN, ls="--", c="gray", lw=1, label="1.48 V thermoneutral")
        plt.xlabel("Current (A)"); plt.ylabel("Cell voltage (V)"); plt.legend()
        out = path.rsplit(".", 1)[0] + "_polarisation.png"
        plt.savefig(out, dpi=200, bbox_inches="tight")
        print("saved", out)
    except ImportError:
        pass


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("mode", choices=["faraday", "polar"])
    ap.add_argument("files", nargs="+")
    ap.add_argument("--area", type=float, default=10.0, help="electrode area, cm2 (polar mode)")
    ap.add_argument("--skip", type=float, default=3.0, help="minutes to skip at start (faraday mode)")
    a = ap.parse_args()
    if a.mode == "faraday":
        faraday(a.files, a.skip)
    else:
        for p in a.files:
            polar(p, a.area)
