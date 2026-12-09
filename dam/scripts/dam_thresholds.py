#!/usr/bin/env python3
import argparse
import time

from dam_lib import DamClient, reset_system

GATE_REG = 3
LEVEL_REG = 0
OVERFLOW_COIL = 4


def bracket_overflow(client, poll_interval=1.0, timeout=120):
    reset_system()
    if client.read_coil(OVERFLOW_COIL):
        print("  [!] alarm already active after reset, run skipped")
        return None
    client.write_reg(GATE_REG, 0)
    last_false = None
    elapsed = 0
    while elapsed < timeout:
        level = client.read_reg(LEVEL_REG)
        alarm = client.read_coil(OVERFLOW_COIL)
        if alarm:
            return last_false, level
        last_false = level
        time.sleep(poll_interval)
        elapsed += poll_interval
    print("  [!] timeout without triggering")
    return last_false, None


def main():
    parser = argparse.ArgumentParser(description="Dam overflow alarm threshold")
    parser.add_argument("--runs", type=int, default=3, help="number of independent runs")
    parser.add_argument("--poll", type=float, default=1.0, help="polling interval in seconds")
    args = parser.parse_args()

    with DamClient() as client:
        results = []
        for i in range(1, args.runs + 1):
            print(f"[*] Run {i}/{args.runs}")
            lo, hi = bracket_overflow(client, poll_interval=args.poll)
            print(f"    threshold bracketed between {lo} (no alarm) and {hi} (alarm)")
            if lo is not None and hi is not None:
                results.append((lo, hi))

        if results:
            los = [lo for lo, _ in results]
            his = [hi for _, hi in results]
            print("\n[*] Summary")
            print(f"    lower bound : {min(los)}-{max(los)}")
            print(f"    upper bound : {min(his)}-{max(his)}")
            mid = (max(los) + min(his)) / 2
            print(f"    estimated threshold : ~{mid:.0f} raw (~{mid/100:.1f} m on /100 scale)")


if __name__ == "__main__":
    main()
