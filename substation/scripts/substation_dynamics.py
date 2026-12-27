#!/usr/bin/env python3
import socket
import struct
import sys
import time

from substation_lib import IEC104Client, parse_asdu


def send_dco(c, ioa, select, dcs):
    dco = (0x80 if select else 0x00) | (dcs & 0x03)
    asdu = bytes([46, 1, 6, 0]) + struct.pack("<H", c.ca) + ioa.to_bytes(3, "little") + bytes([dco])
    c._send_i(asdu)


def drain(c, t=1.0):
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


def main():
    ioa = int(sys.argv[1]) if len(sys.argv) > 1 else 5
    secs = float(sys.argv[2]) if len(sys.argv) > 2 else 15.0

    with IEC104Client() as c:
        send_dco(c, ioa, True, 1)
        drain(c, 1.0)
        t0 = time.time()
        send_dco(c, ioa, False, 1)

        series = []
        c.sock.settimeout(1.0)
        acks = 0
        while time.time() - t0 < secs:
            try:
                r = c.recv_apdu()
            except socket.timeout:
                continue
            if r is None:
                break
            if r[0] != "I":
                continue
            acks += 1
            if acks % 8 == 0:
                c._send_s()
            p = parse_asdu(r[2])
            if not p:
                continue
            now = round(time.time() - t0, 3)
            for o in p["objects"]:
                if o["ioa"] in (201, 204) and "float" in o["value"]:
                    series.append((now, o["ioa"], o["value"]["float"]))

        send_dco(c, ioa, True, 2)
        drain(c, 1.0)
        send_dco(c, ioa, False, 2)
        drain(c, 1.5)

        print(f"step: open breaker {ioa}  (t=0 at execute)\n")
        print("t(s)     IOA   value")
        for t, i, v in series:
            print(f"{t:7.3f}  {i}  {v}")


if __name__ == "__main__":
    main()
