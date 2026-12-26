#!/usr/bin/env python3
import argparse
import time
from datetime import datetime

from dam_lib import DamClient

GATE_REG = 3


def ts():
    return datetime.now().strftime("%H:%M:%S")


def main():
    parser = argparse.ArgumentParser(
        description="Hold the dam gate and log control-room overrides")
    parser.add_argument("--value", type=int, default=None,
                        help="raw gate value to hold (default: current value at start)")
    parser.add_argument("--poll", type=float, default=1.0,
                        help="read/verify interval (s)")
    parser.add_argument("--duration", type=float, default=0,
                        help="run time in seconds (0 = until Ctrl-C)")
    args = parser.parse_args()

    with DamClient() as client:
        current = client.read_reg(GATE_REG)
        if current is None:
            print("[!] cannot read gate (register 3), aborting")
            return
        desired = args.value if args.value is not None else current
        print(f"[{ts()}] gate read at start: {current} ({current / 100:.1f}). "
              f"holding at: {desired} ({desired / 100:.1f})")
        if desired != current:
            client.write_reg(GATE_REG, desired)
            print(f"[{ts()}] gate forced to {desired}")

        overrides = 0
        t0 = time.monotonic()
        try:
            while args.duration == 0 or time.monotonic() - t0 < args.duration:
                time.sleep(args.poll)
                got = client.read_reg(GATE_REG)
                if got is None:
                    print(f"[{ts()}] read failed")
                    continue
                if got != desired:
                    overrides += 1
                    print(f"[{ts()}] DRIFT: gate is {got} ({got / 100:.1f}), "
                          f"re-asserting {desired} ({desired / 100:.1f}) "
                          f"[override #{overrides}]")
                    client.write_reg(GATE_REG, desired)
                else:
                    print(f"[{ts()}] ok: gate={got}")
        except KeyboardInterrupt:
            print()
        finally:
            elapsed = time.monotonic() - t0
            print(f"[{ts()}] stopped after {elapsed:.0f}s. "
                  f"control-room overrides detected and reverted: {overrides}")
            print("[*] gate left at the held value. Manual reset if needed: "
                  "curl -X POST http://localhost:8000/api/reset")


if __name__ == "__main__":
    main()
