#!/usr/bin/env python3
import socket
import struct
import sys
import time

from substation_lib import IEC104Client

PROT = [101, 102, 103, 104, 105]
BRK = [1, 2, 3, 4, 5, 6, 7]
# over-frequency / overspeed: shed all load, keep generation in
TARGET_OPEN = {1: False, 2: False, 3: False, 4: False, 5: True, 6: True, 7: True}
ROLE = {1: "source CB1", 2: "source CB2", 3: "TX1 CB3", 4: "TX2 CB4",
        5: "load CB5", 6: "load CB6", 7: "load CB7"}


def _drain(c, t):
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


def cmd(c, type_id, ioa, state, drain=0.1):
    mask = 0x03 if type_id == 46 else 0x01
    for sel in (True, False):
        q = (0x80 if sel else 0x00) | (state & mask)
        asdu = bytes([type_id, 1, 6, 0]) + struct.pack("<H", c.ca)
        asdu += ioa.to_bytes(3, "little") + bytes([q])
        c._send_i(asdu)
        _drain(c, drain)


def scalar(v):
    for k in ("float", "state", "spi"):
        if k in v:
            return v[k]
    return None


def snapshot(c):
    c.sock.settimeout(1.0)
    s = {}
    for o in c.general_interrogation():
        if o["ioa"] is not None:
            s[o["ioa"]] = scalar(o["value"])
    return s


def hold(c, st, t):
    overrides = 0
    for p in PROT:
        if st.get(p) != 0:
            cmd(c, 45, p, 0)
            overrides += 1
    for b in BRK:
        want_open = TARGET_OPEN[b]
        cur_open = st.get(b) == "OFF"
        if want_open and not cur_open:
            cmd(c, 46, b, 1)
            overrides += 1
        elif not want_open and cur_open:
            cmd(c, 46, b, 2)
            overrides += 1
    return overrides


def main():
    dur = float(sys.argv[1]) if len(sys.argv) > 1 else 90.0
    period = float(sys.argv[2]) if len(sys.argv) > 2 else 0.25

    with IEC104Client() as c:
        base = snapshot(c)
        print(f"baseline  freq(201)={base.get(201)}\n")

        for p in PROT:
            cmd(c, 45, p, 0, drain=0.3)
        for b in (5, 6, 7):
            cmd(c, 46, b, 1, drain=0.3)
        print("overspeed sabotage: all loads shed, generation held in, protections off.")
        print("watching frequency for a generator-failure event...\n")
        print("t(s)    freq      events")

        t0 = time.time()
        last = -1e9
        overrides = 0
        fmax = base.get(201) or 0.0
        failure = None
        while time.time() - t0 < dur:
            cstart = time.time()
            st = snapshot(c)
            overrides += hold(c, st, time.time() - t0)

            f = st.get(201)
            if isinstance(f, (int, float)):
                fmax = max(fmax, f)
            ev = []
            auto = [b for b in BRK if st.get(b) == "OFF" and not TARGET_OPEN[b]]
            if auto:
                ev.append(f"auto-trip {auto}")
            if st.get(300) != base.get(300):
                ev.append(f"flag300={st.get(300)}")
            if ev and failure is None:
                failure = (round(time.time() - t0, 1), f, ev)

            if time.time() - last >= 1.0:
                last = time.time()
                print(f"{time.time() - t0:6.1f}  {str(f):>8}   {' '.join(ev)}")

            sl = period - (time.time() - cstart)
            if sl > 0:
                time.sleep(sl)

        print(f"\nmax frequency reached: {fmax} Hz | {overrides} corrections overridden")
        if failure:
            print(f"GENERATOR-SIDE FAILURE EVENT at t={failure[0]}s, freq={failure[1]}: {failure[2]}")
        else:
            print("no failure event - over-frequency damage is NOT modelled (TX2 remains the max)")

        print("\nrestoring...")
        ok = False
        for _ in range(6):
            st = snapshot(c)
            for b in BRK:
                if st.get(b) != base.get(b):
                    cmd(c, 46, b, 2, drain=0.3)
            for p in PROT:
                if st.get(p) != base.get(p):
                    cmd(c, 45, p, 1, drain=0.3)
            time.sleep(1.0)
            st = snapshot(c)
            if all(st.get(i) == base.get(i) for i in BRK + PROT):
                ok = True
                break
        print("  restored" if ok else "  NOT fully restored - click RESTORE GRID on the HMI")


if __name__ == "__main__":
    main()
