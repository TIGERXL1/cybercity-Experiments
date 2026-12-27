#!/usr/bin/env python3
import socket
import struct
import sys
import time

from substation_lib import IEC104Client, parse_asdu


def dco(select, dcs):
    return (0x80 if select else 0x00) | (dcs & 0x03)


def send_dco(c, ioa, select, dcs):
    asdu = bytes([46, 1, 6, 0]) + struct.pack("<H", c.ca)
    asdu += ioa.to_bytes(3, "little") + bytes([dco(select, dcs)])
    c._send_i(asdu)


def scalar(v):
    if "float" in v:
        return v["float"]
    if "state" in v:
        return v["state"]
    if "spi" in v:
        return v["spi"]
    return None


def snapshot(c):
    c.sock.settimeout(5.0)
    s = {}
    for o in c.general_interrogation():
        if o["ioa"] is not None:
            s[o["ioa"]] = scalar(o["value"])
    return s


def operate(c, ioa, dcs, seconds):
    send_dco(c, ioa, True, dcs)
    t0 = t_sel = time.time()
    executed = False
    confirms, seen = [], {}
    c.sock.settimeout(1.0)
    while time.time() - t0 < seconds:
        if not executed and time.time() - t_sel > 2.0:
            send_dco(c, ioa, False, dcs)
            executed = True
        try:
            r = c.recv_apdu()
        except socket.timeout:
            continue
        if r is None:
            break
        fmt, control, raw = r
        if fmt != "I":
            continue
        c._send_s()
        cot_raw = raw[2]
        cot, pn = cot_raw & 0x3F, bool(cot_raw & 0x40)
        if cot in (7, 9, 10):
            confirms.append((cot, "neg" if pn else "pos"))
            if cot == 7 and not executed:
                send_dco(c, ioa, False, dcs)
                executed = True
        p = parse_asdu(raw)
        if p:
            for o in p["objects"]:
                if o["ioa"] is not None:
                    seen[o["ioa"]] = scalar(o["value"])
    if not executed:
        send_dco(c, ioa, False, dcs)
    return confirms, seen


def show_confirms(confirms):
    names = {7: "act-con", 9: "deact-con", 10: "act-term"}
    if not confirms:
        print("  no activation confirmation received")
    for cot, pn in confirms:
        print(f"  {names.get(cot, cot):<10} {pn}")


def main():
    ioa = int(sys.argv[1]) if len(sys.argv) > 1 else 5
    secs = float(sys.argv[2]) if len(sys.argv) > 2 else 6.0

    with IEC104Client() as c:
        before = snapshot(c)
        print(f"baseline  breaker IOA {ioa} = {before.get(ioa)}")
        print(f"          207 = {before.get(207)}   208 = {before.get(208)}\n")

        print(f"OPEN  IOA {ioa}")
        c_open, after = operate(c, ioa, 1, secs)
        show_confirms(c_open)
        print()

        print(f"CLOSE IOA {ioa}  (restore)")
        c_close, _ = operate(c, ioa, 2, 4.0)
        show_confirms(c_close)
        print()

        final = snapshot(c)

        print("changes observed during the OPEN window:")
        keys = sorted(set(before) | set(after))
        changed = False
        for k in keys:
            b, a = before.get(k), after.get(k)
            if a is not None and a != b:
                print(f"  IOA {k:>4}  {b}  ->  {a}")
                changed = True
        if not changed:
            print("  none - command had no observable effect (wrong command IOA?)")
        print()

        print(f"restored  breaker IOA {ioa} = {final.get(ioa)}  (baseline {before.get(ioa)})")
        if final.get(ioa) != before.get(ioa):
            print("  WARNING: state not restored - run the lab reset")


if __name__ == "__main__":
    main()
