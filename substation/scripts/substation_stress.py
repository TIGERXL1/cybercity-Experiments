#!/usr/bin/env python3
import socket
import struct
import sys
import time

from substation_lib import IEC104Client

PROT = [101, 102, 103, 104, 105]
BRK = [1, 2, 3, 4, 5, 6, 7]


def _drain(c):
    c.sock.settimeout(1.5)
    t = time.time()
    while time.time() - t < 1.5:
        try:
            r = c.recv_apdu()
        except socket.timeout:
            break
        if r is None:
            break
        if r[0] == "I":
            c._send_s()


def command_breaker(c, ioa, dcs):
    for sel in (True, False):
        dco = (0x80 if sel else 0x00) | (dcs & 0x03)
        asdu = bytes([46, 1, 6, 0]) + struct.pack("<H", c.ca) + ioa.to_bytes(3, "little") + bytes([dco])
        c._send_i(asdu)
        _drain(c)


def command_prot(c, ioa, scs):
    for sel in (True, False):
        sco = (0x80 if sel else 0x00) | (scs & 0x01)
        asdu = bytes([45, 1, 6, 0]) + struct.pack("<H", c.ca) + ioa.to_bytes(3, "little") + bytes([sco])
        c._send_i(asdu)
        _drain(c)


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


def main():
    seq = [int(x) for x in sys.argv[1].split(",")] if len(sys.argv) > 1 else BRK

    with IEC104Client() as c:
        base = snapshot(c)
        print(f"baseline  freq={base.get(201)}  V={base.get(202)}/{base.get(203)}  "
              f"prot={[base.get(i) for i in PROT]}\n")

        opened, auto = [], None
        for ioa in seq:
            command_breaker(c, ioa, 1)
            opened.append(ioa)
            st = snapshot(c)
            prot = [st.get(i) for i in PROT]
            extra = [b for b in BRK if b not in opened and st.get(b) != base.get(b)]
            protchg = [p for p in PROT if st.get(p) != base.get(p)]
            print(f"opened {opened}  freq={st.get(201)}  V={st.get(202)}/{st.get(203)}  "
                  f"204={st.get(204)}  prot={prot}")
            if extra:
                print(f"  AUTO-TRIP breakers: {extra}")
            if protchg:
                print(f"  PROTECTION operated: {protchg}")
            if extra or protchg:
                auto = (list(opened), extra, protchg, st.get(201))
                break

        print("\nrestoring...")
        for ioa in reversed(opened):
            command_breaker(c, ioa, 2)
        st = snapshot(c)
        for b in BRK:
            if st.get(b) != base.get(b):
                command_breaker(c, b, 2)
        st = snapshot(c)
        for p in PROT:
            if st.get(p) != base.get(p):
                command_prot(c, p, 1)
        final = snapshot(c)
        bad = [i for i in BRK + PROT if final.get(i) != base.get(i)]
        print("restored" if not bad else f"NOT fully restored: {bad} - run reset")

        if auto:
            print(f"\nfirst autonomous reaction: opened={auto[0]}  freq={auto[3]}  "
                  f"extra_breakers={auto[1]}  protections={auto[2]}")
        else:
            print("\nno autonomous protective action across the sequence")


if __name__ == "__main__":
    main()
