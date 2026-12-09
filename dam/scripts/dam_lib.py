import subprocess
import threading
import time

from pymodbus.client import ModbusTcpClient

HOST = "127.0.0.1"
PORT = 5020
SLAVE = 1
RESET_URL = "http://localhost:8000/api/reset"

_SLAVE_KWARGS = ("slave", "unit", "device_id")


class DamClient:

    def __init__(self, host=HOST, port=PORT, slave=SLAVE):
        self.slave = slave
        self._client = ModbusTcpClient(host, port=port)
        self._lock = threading.Lock()

    def connect(self):
        return self._client.connect()

    def close(self):
        self._client.close()

    def __enter__(self):
        if not self.connect():
            raise ConnectionError(f"Cannot connect to Modbus on {HOST}:{PORT}")
        return self

    def __exit__(self, *exc):
        self.close()

    def _call(self, method_name, **fixed):
        method = getattr(self._client, method_name)
        last_exc = None
        with self._lock:
            for kwarg in _SLAVE_KWARGS:
                try:
                    return method(**fixed, **{kwarg: self.slave})
                except TypeError as exc:
                    last_exc = exc
                    continue
            try:
                return method(**fixed)
            except TypeError:
                raise last_exc

    def read_regs(self, start=0, count=9):
        r = self._call("read_holding_registers", address=start, count=count)
        return r.registers if not r.isError() else None

    def read_reg(self, addr):
        regs = self.read_regs(start=addr, count=1)
        return regs[0] if regs else None

    def read_coil(self, addr):
        r = self._call("read_coils", address=addr, count=1)
        return bool(r.bits[0]) if not r.isError() else None

    def read_coils(self, start=0, count=9):
        r = self._call("read_coils", address=start, count=count)
        return list(r.bits[:count]) if not r.isError() else None

    def write_reg(self, addr, value):
        return self._call("write_register", address=addr, value=value)

    def write_coil(self, addr, value):
        return self._call("write_coil", address=addr, value=bool(value))


def reset_system(settle=1.5):
    subprocess.run(["curl", "-s", "-X", "POST", RESET_URL], check=True)
    time.sleep(settle)
