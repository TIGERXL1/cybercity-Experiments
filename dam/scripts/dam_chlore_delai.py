#!/usr/bin/env python3
import argparse
import csv
import math
import time

from dam_lib import DamClient, reset_system

DOSING_REG = 4
CHEM_COIL = 5
DEFAULT_SETPOINTS = [850, 1000, 1200, 1600, 2000, 3000, 5000]
POLL = 0.3
TIMEOUT = 90


def measure_delay(client, setpoint):
    reset_system()
    if client.read_coil(CHEM_COIL):
        print(f"    [!] setpoint {setpoint}: alarm already active after reset, skipped")
        return None
    t0 = time.monotonic()
    client.write_reg(DOSING_REG, setpoint)
    while time.monotonic() - t0 < TIMEOUT:
        if client.read_coil(CHEM_COIL):
            return round(time.monotonic() - t0, 2)
        time.sleep(POLL)
    return None


def estimate_tau(setpoint_raw, delay, threshold_ppm=8.0, base_ppm=2.5):
    s = setpoint_raw / 100
    if delay is None or s <= threshold_ppm:
        return None
    ratio = (s - threshold_ppm) / (s - base_ppm)
    return round(-delay / math.log(ratio), 1)


def main():
    parser = argparse.ArgumentParser(description="Chlorine dilution dynamics (dam)")
    parser.add_argument("--setpoints", type=int, nargs="+", default=DEFAULT_SETPOINTS,
                        help="raw setpoints to test (/100 = ppm)")
    parser.add_argument("--csv", default="dam_chlore_delai.csv", help="output CSV file")
    parser.add_argument("--plot", action="store_true", help="generate a PNG graph (matplotlib)")
    args = parser.parse_args()

    rows = []
    with DamClient() as client:
        for s in args.setpoints:
            delay = measure_delay(client, s)
            tau = estimate_tau(s, delay)
            print(f"setpoint {s} ({s/100} ppm)  ->  delay = {delay} s  |  estimated tau = {tau} s")
            rows.append((s, s / 100, delay, tau))

    with open(args.csv, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["setpoint_raw", "setpoint_ppm", "delay_s", "estimated_tau_s"])
        w.writerows(rows)
    print(f"\n[*] CSV written : {args.csv}")

    if args.plot:
        _plot(rows)


def _plot(rows):
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        print("[!] matplotlib missing, graph skipped (pip install matplotlib)")
        return

    pts = [(ppm, d) for _, ppm, d, _ in rows if d is not None]
    if not pts:
        print("[!] no valid point to plot")
        return
    taus = [t for *_, t in rows if t is not None]
    tau = sum(taus) / len(taus) if taus else 11.0

    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    gx = [min(xs) + 0.25 * i for i in range(int((max(xs) - min(xs)) / 0.25) + 1)]
    gy = [-tau * math.log((s - 8.0) / (s - 2.5)) for s in gx if s > 8.0]
    gx = [s for s in gx if s > 8.0]

    plt.figure(figsize=(8, 5))
    plt.plot(gx, gy, "-", label=f"First-order model (tau={tau:.0f} s)")
    plt.plot(xs, ys, "o", markersize=8, label="Measurement")
    plt.xlabel("Dosing setpoint (ppm)")
    plt.ylabel("Delay until alarm (s)")
    plt.title("Chlorine alarm trigger delay vs setpoint")
    plt.grid(True, alpha=0.3)
    plt.legend()
    plt.tight_layout()
    out = "chlore-delai.png"
    plt.savefig(out, dpi=130)
    print(f"[*] Graph written : {out}")


if __name__ == "__main__":
    main()
