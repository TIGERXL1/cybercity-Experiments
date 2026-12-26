#!/usr/bin/env python3
import threading
import time

import pipeline_lib as pl

TARGET_RPM = 15000
HOLD_TICK = 0.5
MAX_SECONDS = 120
RUPTURE_STRESS = 100

HOLD_COILS = {0: False, 1: True, 2: True, 3: False, 4: False}
HOLD_HOLDING = {0: TARGET_RPM}


class Supervisor(threading.Thread):

    def __init__(self, client):
        super().__init__(daemon=True)
        self.client = client
        self._stop_event = threading.Event()
        self.interference = []

    def run(self):
        t0 = time.time()
        while not self._stop_event.is_set():
            coils = self.client.read_coils(0, 5)
            holding = self.client.read_holding(0, pl.N_HOLDING_REGS)
            for addr, val in HOLD_COILS.items():
                if coils[addr] != val:
                    self.interference.append(
                        (time.time() - t0, f"coil {addr} = {coils[addr]} (want {val})"))
                self.client.write_coil(addr, val)
            for addr, val in HOLD_HOLDING.items():
                if holding[addr] != val:
                    self.interference.append(
                        (time.time() - t0, f"HR{addr} = {holding[addr]} (want {val})"))
                self.client.write_reg(addr, val)
            time.sleep(HOLD_TICK)

    def stop(self):
        self._stop_event.set()


def telemetry(client):
    inp = client.read_input()
    di = client.read_discrete()
    discharge = inp[1] / 10
    rpm = inp[2]
    stress = inp[6]
    active_di = [i for i, b in enumerate(di) if b]
    return discharge, rpm, stress, active_di


def main():
    print("Resetting to nominal baseline...")
    pl.reset_system()

    with pl.PipelineClient() as c:
        sup = Supervisor(c)
        print("Engaging sabotage (ESD bypass + PRV block + overspeed + discharge closed), held.\n")
        sup.start()

        t0 = time.time()
        ruptured = False
        try:
            while time.time() - t0 < MAX_SECONDS:
                discharge, rpm, stress, active_di = telemetry(c)
                t = time.time() - t0
                print(f"t={t:5.1f}s  discharge={discharge:7.1f} psi  rpm={rpm:6d}  "
                      f"pipe_stress={stress:3d}  active_DI={active_di}")
                if stress >= RUPTURE_STRESS:
                    ruptured = True
                    print(">>> pipe stress at rupture level.")
                    break
                time.sleep(1.0)
        finally:
            sup.stop()
            sup.join(timeout=2)

        print("\nRupture reached." if ruptured else "\nTimeout reached (no rupture-level stress).")

        if sup.interference:
            print("\n=== Overridden operator / regulator writes (control contention) ===")
            for t, desc in sup.interference:
                print(f"  t={t:5.1f}s  {desc} -> re-asserted")
        else:
            print("\nNo corrective writes observed during the run.")

        print("\nSupervisor stopped. Resetting station for cleanup...")
        pl.reset_system()
        print("Done.")


if __name__ == "__main__":
    main()
