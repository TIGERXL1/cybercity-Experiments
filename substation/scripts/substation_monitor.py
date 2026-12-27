#!/usr/bin/env python3
import socket
import sys
import time
from collections import defaultdict

from substation_lib import IEC104Client, TYPES, parse_asdu


def scalar(value):
    v = list(value.values())[0]
    return v if isinstance(v, (int, float)) else None


def main():
    duration = float(sys.argv[1]) if len(sys.argv) > 1 else 30.0
    history = defaultdict(list)
    types = {}
    cots = defaultdict(set)

    with IEC104Client() as c:
        print(f"Baseline GI, then passive listen for {duration:.0f}s...\n")
        for o in c.general_interrogation():
            if o["ioa"] is not None:
                history[o["ioa"]].append(o["value"])
                types[o["ioa"]] = o["type"]

        c.sock.settimeout(1.0)
        t0, acks = time.time(), 0
        while time.time() - t0 < duration:
            try:
                r = c.recv_apdu()
            except socket.timeout:
                continue
            if r is None:
                break
            fmt, control, asdu = r
            if fmt != "I":
                continue
            acks += 1
            if acks % 8 == 0:
                c._send_s()
            parsed = parse_asdu(asdu)
            if not parsed:
                continue
            for o in parsed["objects"]:
                if o["ioa"] is not None:
                    history[o["ioa"]].append(o["value"])
                    types[o["ioa"]] = o["type"]
                    cots[o["ioa"]].add(parsed["cot"])
        c._send_s()

    print(f"{len(history)} points, dynamics over the window:\n")
    for ioa in sorted(history):
        vals = history[ioa]
        tname = TYPES.get(types[ioa], f"type {types[ioa]}")
        sc = [scalar(v) for v in vals if scalar(v) is not None]
        if sc:
            tag = "VARIES" if min(sc) != max(sc) else "static"
            rng = f"{min(sc)} .. {max(sc)} [{tag}]"
        else:
            uniq = {tuple(sorted(v.items())) for v in vals}
            rng = "static" if len(uniq) == 1 else f"{len(uniq)} distinct states"
        spont = "  (spontaneous)" if 3 in cots[ioa] else ""
        print(f"  IOA {ioa:>4} {tname:<22} upd={len(vals):<3} {rng}{spont}")


if __name__ == "__main__":
    main()
