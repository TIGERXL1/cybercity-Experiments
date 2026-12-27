#!/usr/bin/env python3
import socket
import struct

HOST = "127.0.0.1"
PORT = 5022
TIMEOUT = 5.0
CA = 1   # common address of ASDU (adjust if the outstation uses another)

COT = {3: "spontaneous", 5: "request", 6: "activation", 7: "act-con", 8: "deact",
       9: "deact-con", 10: "act-term", 20: "interrogated", 44: "unknown-type",
       45: "unknown-cot", 46: "unknown-ca", 47: "unknown-ioa"}

TYPES = {1: "M_SP_NA_1 single-point", 3: "M_DP_NA_1 double-point",
         5: "M_ST_NA_1 step-position", 7: "M_BO_NA_1 bitstring",
         9: "M_ME_NA_1 normalized", 11: "M_ME_NB_1 scaled", 13: "M_ME_NC_1 float",
         30: "M_SP_TB_1 single+time", 31: "M_DP_TB_1 double+time",
         36: "M_ME_TF_1 float+time", 45: "C_SC_NA_1 single-cmd",
         46: "C_DC_NA_1 double-cmd", 70: "M_EI_NA_1 end-of-init",
         100: "C_IC_NA_1 interrogation"}

# value bytes per information element (IOA excluded), monitor types without time tag
ELEMENT_SIZE = {1: 1, 3: 1, 5: 2, 9: 3, 11: 3, 13: 5}


def _qds(q):
    f = [n for b, n in ((0x80, "IV"), (0x40, "NT"), (0x20, "SB"), (0x10, "BL")) if q & b]
    return ",".join(f) if f else "ok"


def decode_element(type_id, b):
    if type_id == 1:
        return {"spi": b[0] & 0x01, "q": _qds(b[0] & 0xF0)}
    if type_id == 3:
        dpi = b[0] & 0x03
        return {"dpi": dpi, "state": {0: "indet", 1: "OFF", 2: "ON", 3: "indet"}[dpi]}
    if type_id == 9:
        return {"norm": round(struct.unpack("<h", b[0:2])[0] / 32768.0, 5), "q": _qds(b[2])}
    if type_id == 11:
        return {"scaled": struct.unpack("<h", b[0:2])[0], "q": _qds(b[2])}
    if type_id == 13:
        return {"float": round(struct.unpack("<f", b[0:4])[0], 4), "q": _qds(b[4])}
    if type_id == 5:
        return {"vti": b[0] & 0x7F, "q": _qds(b[1])}
    return {"raw": b.hex()}


def parse_asdu(asdu):
    if len(asdu) < 6:
        return None
    type_id, vsq, cot_b = asdu[0], asdu[1], asdu[2]
    sq, n, cot = vsq & 0x80, vsq & 0x7F, cot_b & 0x3F
    ca = struct.unpack("<H", asdu[4:6])[0]
    body, off, objects = asdu[6:], 0, []
    size = ELEMENT_SIZE.get(type_id)
    if size is None:
        objects.append({"ioa": None, "type": type_id, "value": {"raw": body.hex()}})
        return {"type": type_id, "cot": cot, "ca": ca, "objects": objects}
    base_ioa = None
    if sq:
        base_ioa = int.from_bytes(body[0:3], "little")
        off = 3
    for i in range(n):
        if sq:
            ioa = base_ioa + i
        else:
            ioa = int.from_bytes(body[off:off + 3], "little")
            off += 3
        objects.append({"ioa": ioa, "type": type_id, "value": decode_element(type_id, body[off:off + size])})
        off += size
    return {"type": type_id, "cot": cot, "ca": ca, "objects": objects}


class IEC104Client:

    def __init__(self, host=HOST, port=PORT, ca=CA):
        self.host, self.port, self.ca = host, port, ca
        self.ns = self.nr = 0
        self.sock = None

    def connect(self):
        self.sock = socket.create_connection((self.host, self.port), timeout=TIMEOUT)
        self.sock.settimeout(TIMEOUT)

    def close(self):
        if self.sock:
            self.sock.close()

    def __enter__(self):
        self.connect()
        self.startdt()
        return self

    def __exit__(self, *exc):
        self.close()

    def _send(self, control, asdu=b""):
        self.sock.sendall(bytes([0x68, len(control) + len(asdu)]) + control + asdu)

    def _send_u(self, cmd):
        self._send(bytes([cmd, 0x00, 0x00, 0x00]))

    def _send_s(self):
        self._send(bytes([0x01, 0x00, (self.nr << 1) & 0xFF, (self.nr >> 7) & 0xFF]))

    def _send_i(self, asdu):
        c = bytes([(self.ns << 1) & 0xFF, (self.ns >> 7) & 0xFF,
                   (self.nr << 1) & 0xFF, (self.nr >> 7) & 0xFF])
        self._send(c, asdu)
        self.ns = (self.ns + 1) & 0x7FFF

    def _recvn(self, n):
        buf = b""
        while len(buf) < n:
            chunk = self.sock.recv(n - len(buf))
            if not chunk:
                break
            buf += chunk
        return buf

    def recv_apdu(self):
        hdr = self._recvn(2)
        if len(hdr) < 2 or hdr[0] != 0x68:
            return None
        body = self._recvn(hdr[1])
        control, asdu = body[:4], body[4:]
        if control[0] & 0x01 == 0:
            fmt = "I"
            self.nr = (self.nr + 1) & 0x7FFF
        elif control[0] & 0x03 == 0x01:
            fmt = "S"
        else:
            fmt = "U"
            if control[0] == 0x43:          # TESTFR act -> con
                self._send_u(0x83)
        return fmt, control, asdu

    def startdt(self):
        self._send_u(0x07)
        r = self.recv_apdu()
        if not r or r[0] != "U" or r[1][0] != 0x0b:
            raise RuntimeError(f"STARTDT not confirmed: {r}")

    def general_interrogation(self):
        asdu = bytes([100, 1, 6, 0]) + struct.pack("<H", self.ca) + bytes([0, 0, 0, 20])
        self._send_i(asdu)
        objects = []
        while True:
            r = self.recv_apdu()
            if r is None:
                break
            fmt, control, asdu = r
            if fmt != "I":
                continue
            parsed = parse_asdu(asdu)
            self._send_s()
            if parsed is None:
                continue
            objects.extend(parsed["objects"])
            if parsed["cot"] == 10:
                break
        return objects
