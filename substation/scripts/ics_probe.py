#!/usr/bin/env python3
import socket

HOST = "127.0.0.1"
PORT = 5022
TIMEOUT = 2.0

# (protocol, client handshake). The outstation answers only the one it speaks.
PROBES = [
    ("Modbus/TCP",       "000100000006010300000001"),                      # read holding register
    ("IEC 60870-5-104",  "680407000000"),                                  # STARTDT act
    ("S7comm / ISO-TSAP", "0300001611e00000000100c0010ac1020100c2020102"), # COTP connection request
    ("EtherNet/IP",      "650004000000000000000000000000000000000001000000"),  # Register Session
]


def probe(payload):
    try:
        s = socket.create_connection((HOST, PORT), timeout=TIMEOUT)
    except OSError as e:
        return f"connect failed: {e}"
    try:
        s.sendall(bytes.fromhex(payload))
        s.settimeout(TIMEOUT)
        data = s.recv(256)
    except socket.timeout:
        return "no reply (silent)"
    except OSError as e:
        return f"error: {e}"
    finally:
        s.close()
    return ("REPLY " + data.hex(" ")) if data else "closed, no data"


def main():
    print(f"Probing {HOST}:{PORT} with candidate ICS handshakes\n")
    for name, payload in PROBES:
        print(f"[{name}]")
        print(f"  sent: {payload}")
        print(f"  recv: {probe(payload)}\n")


if __name__ == "__main__":
    main()
