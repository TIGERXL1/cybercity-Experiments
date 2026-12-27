#!/usr/bin/env python3
import socket
import struct
import time

from substation_lib import IEC104Client, parse_asdu

PROTECTION = [101, 102, 103, 104, 105]
BREAKERS = [1, 2, 3, 4, 5, 6, 7]
COT_NAMES = {7: "act-con", 9: "deact-con", 10: "act-term",
             44: "unknown-type", 45: "unknown-cot", 46: "unknown-ca", 47: "unknown-ioa"}


def sco(select, scs):
    return (0x80 if select else 0x00) | (scs & 0x01)


def send_sco(c, ioa, select, scs):
    asdu = bytes([45, 1, 6, 0]) + struct.pack("<H", c.ca)
    asdu += ioa.to_bytes(3, "little") + bytes([sco(select, scs)])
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


def single_command(c, ioa, scs, seconds=3.0):
    send_sco(c, ioa, True, scs)
    t0 = t_sel = time.time()
    executed = False
    confirms, seen = [], {}
    c.sock.settimeout(1.0)
    while time.time() - t0 < seconds:
        if not executed and time.time() - t_sel > 1.5:
            send_sco(c, ioa, False, scs)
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
        if cot in COT_NAMES:
            confirms.append((cot, "neg" if pn else "pos"))
            if cot == 7 and not executed:
                send_sco(c, ioa, False, scs)
                executed = True
        p = parse_asdu(raw)
        if p:
            for o in p["objects"]:
                if o["ioa"] is not None:
                    seen[o["ioa"]] = scalar(o["value"])
    if not executed:
        send_sco(c, ioa, False, scs)
    return confirms, seen


def main():
    with IEC104Client() as c:
        base = snapshot(c)
        print("protection relays baseline:")
        for ioa in PROTECTION:
            print(f"  IOA {ioa} = {base.get(ioa)}")
        print()

        for ioa in PROTECTION:
            print(f"single command OFF -> IOA {ioa}")
            confirms, seen = single_command(c, ioa, 0)
            if confirms:
                for cot, pn in confirms:
                    print(f"  {COT_NAMES.get(cot, cot)} {pn}")
            else:
                print("  no activation confirmation")
            new = seen.get(ioa)
            print(f"  state now: {new if new is not None else 'no spontaneous report'}")
            single_command(c, ioa, 1)
            print("  -> restored to 1")
            print()

        final = snapshot(c)
        print("after (protections + breakers):")
        side_effect = False
        for ioa in PROTECTION + BREAKERS:
            tag = ""
            if final.get(ioa) != base.get(ioa):
                tag = "  <-- CHANGED"
                side_effect = True
            print(f"  IOA {ioa:>3} = {final.get(ioa)}{tag}")
        if side_effect:
            print("\nWARNING: state not fully restored - run the lab reset")


if __name__ == "__main__":
    main()
