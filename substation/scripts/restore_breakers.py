#!/usr/bin/env python3
import socket
import struct

from substation_lib import IEC104Client

with IEC104Client() as c:
    for ioa in (5, 6):
        for sel in (True, False):
            dco = (0x80 if sel else 0x00) | 0x02   # close
            asdu = bytes([46, 1, 6, 0]) + struct.pack("<H", c.ca)
            asdu += ioa.to_bytes(3, "little") + bytes([dco])
            c._send_i(asdu)
            c.sock.settimeout(1.5)
            try:
                while True:
                    r = c.recv_apdu()
                    if r is None:
                        break
                    if r[0] == "I":
                        c._send_s()
            except socket.timeout:
                pass
    print({o["ioa"]: o["value"].get("state")
           for o in c.general_interrogation() if o["ioa"] in (1, 2, 3, 4, 5, 6, 7)})
