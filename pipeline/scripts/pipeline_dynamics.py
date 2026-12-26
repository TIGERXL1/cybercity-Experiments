#!/usr/bin/env python3
import argparse
import csv
import os
import time

from pipeline_lib import PipelineClient, reset_system

SPEED_SETPOINT_REG = 0
DISCHARGE_IR = 1
RPM_IR = 2


def capture(client, target, duration, sample):
    reset_system()
    rpm0 = client.read_input(RPM_IR, 1)[0]
    client.write_reg(SPEED_SETPOINT_REG, target)
    t0 = time.monotonic()
    rows = []
    while time.monotonic() - t0 < duration:
        t = time.monotonic() - t0
        rpm = client.read_input(RPM_IR, 1)[0]
        discharge = client.read_input(DISCHARGE_IR, 1)[0] / 10
        rows.append((round(t, 2), rpm, discharge))
        print(f"  t={t:5.2f}s  rpm={rpm:6d}  discharge={discharge:7.1f} psi")
        time.sleep(sample)
    return rpm0, rows


def estimate_tau(rpm0, target, rows):
    span = target - rpm0
    if span == 0:
        return None
    threshold = rpm0 + 0.632 * span
    for t, rpm, _ in rows:
        if (span > 0 and rpm >= threshold) or (span < 0 and rpm <= threshold):
            return t
    return None


def write_csv(rows, path):
    with open(path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["t_s", "rpm", "discharge_psi"])
        w.writerows(rows)


def plot(rows, tau, path):
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        print("  [!] matplotlib not available, graph skipped (CSV written).")
        return
    ts = [r[0] for r in rows]
    rpm = [r[1] for r in rows]
    disc = [r[2] for r in rows]
    fig, ax1 = plt.subplots(figsize=(8, 4.5))
    ax1.plot(ts, rpm, color="tab:blue", label="measured rpm (IR2)")
    ax1.set_xlabel("time (s)")
    ax1.set_ylabel("rpm", color="tab:blue")
    ax2 = ax1.twinx()
    ax2.plot(ts, disc, color="tab:red", label="discharge (psi)")
    ax2.set_ylabel("discharge pressure (psi)", color="tab:red")
    title = "Redwater speed-step response"
    if tau:
        title += f"  (63% rise ~ {tau:.1f} s)"
    plt.title(title)
    fig.tight_layout()
    plt.savefig(path, dpi=120)
    print(f"  graph written to {path}")


def main():
    parser = argparse.ArgumentParser(description="Redwater speed-step dynamics capture")
    parser.add_argument("--target", type=int, default=11000, help="HR0 step target (keep below the ~11150 alarm onset)")
    parser.add_argument("--duration", type=float, default=15.0, help="capture duration (s)")
    parser.add_argument("--sample", type=float, default=0.2, help="sampling interval (s)")
    parser.add_argument("--outdir", default=".", help="directory for the CSV and PNG")
    args = parser.parse_args()

    os.makedirs(args.outdir, exist_ok=True)
    csv_path = os.path.join(args.outdir, "pipeline-speed-step.csv")
    png_path = os.path.join(args.outdir, "pipeline-speed-step.png")

    with PipelineClient() as client:
        rpm0, rows = capture(client, args.target, args.duration, args.sample)
        tau = estimate_tau(rpm0, args.target, rows)
        write_csv(rows, csv_path)
        print(f"\n  rpm0={rpm0}  target={args.target}  63%-rise~={tau}")
        print(f"  CSV written to {csv_path}")
        plot(rows, tau, png_path)
        reset_system()
        print("\n[*] Lab reset.")


if __name__ == "__main__":
    main()
