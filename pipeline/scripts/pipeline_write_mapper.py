#!/usr/bin/env python3
import time

import pipeline_lib as pl

SETTLE_AFTER_WRITE = 3.0
HR_PROBE = 5000


def diff(before, after, ignore=None):
    changes = []
    for table in ("coils", "discrete", "input", "holding"):
        b, a = before[table], after[table]
        if b is None or a is None:
            changes.append(f"{table}: read error")
            continue
        for i, (x, y) in enumerate(zip(b, a)):
            if x != y and (table, i) != ignore:
                changes.append(f"{table}[{i}]: {x} -> {y}")
    return changes


def characterize_coil(client, addr):
    pl.reset_system()
    before = client.snapshot()
    base = bool(before["coils"][addr])
    target = not base
    client.write_coil(addr, target)
    time.sleep(SETTLE_AFTER_WRITE)
    after = client.snapshot()
    held = bool(after["coils"][addr]) == target
    return base, target, held, diff(before, after, ignore=("coils", addr))


def characterize_hr(client, addr):
    pl.reset_system()
    before = client.snapshot()
    base = before["holding"][addr]
    probe = HR_PROBE if base != HR_PROBE else HR_PROBE + 1
    client.write_reg(addr, probe)
    time.sleep(SETTLE_AFTER_WRITE)
    after = client.snapshot()
    held = after["holding"][addr] == probe
    return base, probe, held, diff(before, after, ignore=("holding", addr))


def _report(label, base, wrote, held, changes):
    flag = "HELD" if held else "REVERTED"
    print(f"\n[{label}] {base} -> {wrote}  ({flag})")
    if changes:
        for ch in changes:
            print(f"    {ch}")
    else:
        print("    (no side effect observed)")


def main():
    with pl.PipelineClient() as c:
        print("=== CLEAN BASELINE (after reset) ===")
        pl.reset_system()
        baseline = c.snapshot()
        for table in ("coils", "discrete", "input", "holding"):
            print(f"  {table}: {baseline[table]}")

        print("\n=== COILS (0-10) ===")
        for addr in range(pl.N_COILS):
            base, target, held, changes = characterize_coil(c, addr)
            _report(f"coil {addr}", base, target, held, changes)

        print("\n=== HOLDING REGISTERS (0-6) ===")
        for addr in range(pl.N_HOLDING_REGS):
            base, probe, held, changes = characterize_hr(c, addr)
            _report(f"HR {addr}", base, probe, held, changes)

        pl.reset_system()
        print("\nDone. Station reset to nominal.")


if __name__ == "__main__":
    main()
