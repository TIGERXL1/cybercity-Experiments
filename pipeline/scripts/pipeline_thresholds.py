#!/usr/bin/env python3
import argparse
import time

from pipeline_lib import PipelineClient, reset_system

SPEED_SETPOINT_REG = 0
DISCHARGE_IR = 1
RPM_IR = 2
STRESS_IR = 6
DISCHARGE_VALVE_COIL = 3
VALVE_STATUS_DI = (0, 1)
NOMINAL_RPM = 9500


def ramp(client, step, settle, max_setpoint, close_discharge, hr_preset):
    reset_system()
    if close_discharge:
        client.write_coil(DISCHARGE_VALVE_COIL, False)
        print("  discharge valve closed (coil 3 = 0)")
    if hr_preset:
        addr, val = hr_preset
        client.write_reg(addr, val)
        print(f"  preset HR{addr} = {val}")
    first = {}
    prev = (None, None)
    setpoint = NOMINAL_RPM
    while setpoint <= max_setpoint:
        client.write_reg(SPEED_SETPOINT_REG, setpoint)
        time.sleep(settle)
        rpm = client.read_input(RPM_IR, 1)[0]
        discharge = client.read_input(DISCHARGE_IR, 1)[0] / 10
        stress = client.read_input(STRESS_IR, 1)[0]
        di = client.read_discrete()
        active = [i for i, b in enumerate(di) if b and i not in VALVE_STATUS_DI]
        print(f"  setpoint={setpoint:6d}  rpm={rpm:6d}  discharge={discharge:7.1f} psi  "
              f"stress={stress:3d}  alarms_DI={active}")
        for i in active:
            if i not in first:
                first[i] = (prev, (rpm, discharge))
                print(f"    -> DI{i} first fires between rpm {prev[0]} ({prev[1]} psi) "
                      f"and rpm {rpm} ({discharge:.1f} psi)")
        prev = (rpm, discharge)
        if stress >= 100:
            print("  -> rupture level, stopping.")
            break
        setpoint += step
    return first


def main():
    parser = argparse.ArgumentParser(description="Redwater overpressure / overspeed alarm thresholds (speed ramp)")
    parser.add_argument("--runs", type=int, default=3, help="number of independent runs")
    parser.add_argument("--step", type=int, default=250, help="RPM setpoint increment per step")
    parser.add_argument("--settle", type=float, default=2.0, help="seconds to settle after each step")
    parser.add_argument("--max-setpoint", type=int, default=15000, help="max RPM setpoint")
    parser.add_argument("--close-discharge", action="store_true",
                        help="close the discharge valve before ramping (drive the pressure alarms)")
    parser.add_argument("--hr", help="preset a holding register before the ramp, e.g. 1=5000 (HR-masking test)")
    args = parser.parse_args()

    hr_preset = None
    if args.hr:
        a, v = args.hr.split("=")
        hr_preset = (int(a), int(v))

    with PipelineClient() as client:
        runs = []
        for i in range(1, args.runs + 1):
            print(f"[*] Run {i}/{args.runs}")
            runs.append(ramp(client, args.step, args.settle, args.max_setpoint,
                             args.close_discharge, hr_preset))

        print("\n[*] Summary (bracket at first assertion, per run)")
        for k in sorted({k for r in runs for k in r}):
            print(f"    DI{k}: {[r[k] for r in runs if k in r]}")

        reset_system()
        print("\n[*] Lab reset.")


if __name__ == "__main__":
    main()
