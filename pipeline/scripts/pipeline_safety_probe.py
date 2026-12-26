#!/usr/bin/env python3
import pipeline_lib as pl

CANDIDATES = [0, 1, 5, 6, 7, 8, 9, 10]


def main():
    results = {}
    with pl.PipelineClient() as c:
        for addr in CANDIDATES:
            pl.reset_system()
            base = c.read_coils(start=addr, count=1)[0]
            c.write_coil(addr, not base)
            note = input(
                f"coil {addr}: {base} -> {not base} written. "
                f"Read the HMI safety panel, type what changed (Enter = nothing): "
            )
            results[addr] = note.strip()
        pl.reset_system()

    print("\n=== Safety coil map (HMI observations) ===")
    for addr, note in results.items():
        print(f"  coil {addr}: {note or '(no change seen)'}")


if __name__ == "__main__":
    main()
