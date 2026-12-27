#!/usr/bin/env python3
import socket
import struct
import time

from substation_lib import IEC104Client

BRK = [1, 2, 3, 4, 5, 6, 7]
PROT = [101, 102, 103, 104, 105]
FLOATS = [201, 202, 203, 204, 207, 208, 209, 210, 211]


def _drain(c, t=1.5):
    c.sock.settimeout(t)
    s = time.time()
    while time.time() - s < t:
        try:
            r = c.recv_apdu()
        except socket.timeout:
            break
        if r is None:
            break
        if r[0] == "I":
            c._send_s()


def cmd_breaker(c, ioa, dcs):
    for sel in (True, False):
        dco = (0x80 if sel else 0x00) | (dcs & 0x03)
        asdu = bytes([46, 1, 6, 0]) + struct.pack("<H", c.ca) + ioa.to_bytes(3, "little") + bytes([dco])
        c._send_i(asdu)
        _drain(c)


def scalar(v):
    for k in ("float", "state", "spi"):
        if k in v:
            return v[k]
    return None


def snapshot(c):
    c.sock.settimeout(5.0)
    s = {}
    for o in c.general_interrogation():
        if o["ioa"] is not None:
            s[o["ioa"]] = scalar(o["value"])
    return s


def main():
    with IEC104Client() as c:
        base = snapshot(c)
        hdr = "brk  " + "  ".join(f"{f:>7}" for f in FLOATS) + "   role / notes"
        print(hdr)
        print("-" * len(hdr))

        for ioa in BRK:
            cmd_breaker(c, ioa, 1)
            st = snapshot(c)
            deltas = []
            for f in FLOATS:
                b, a = base.get(f), st.get(f)
                if isinstance(a, (int, float)) and isinstance(b, (int, float)):
                    deltas.append(a - b)
                else:
                    deltas.append(None)
            auto = [b for b in BRK if b != ioa and st.get(b) != base.get(b)]
            df = deltas[0]
            if df is None:
                role = "?"
            elif df <= -0.3:
                role = "SOURCE (freq down)"
            elif df >= 0.3:
                role = "LOAD (freq up)"
            else:
                role = "tie (freq flat)"
            if auto:
                role += f"  auto-trip:{auto}"
            cells = "  ".join(f"{d:+7.2f}" if d is not None else "   n/a " for d in deltas)
            print(f"{ioa:>3}  {cells}   {role}")

            cmd_breaker(c, ioa, 2)
            for _ in range(3):
                time.sleep(0.5)
                stv = snapshot(c)
                bad = [b for b in BRK if stv.get(b) != base.get(b)]
                if not bad:
                    break
                for b in bad:
                    cmd_breaker(c, b, 2)

        final = snapshot(c)
        bad = [i for i in BRK + PROT if final.get(i) != base.get(i)]
        print("\n" + ("all restored" if not bad else f"NOT restored: {bad} - run restore_breakers / reset"))


if __name__ == "__main__":
    main()
