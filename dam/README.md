# Dam Scenario — HydraGuard (SCADA/ICS, Modbus/TCP)

Black-box analysis of CyberCity's "Dam" scenario: a dam feeding a water treatment station, controlled over Modbus/TCP, without authentication.

> Local, isolated test environment, for educational purposes. See the [usage scope](../README.md#scope-and-usage).

---

## 1. Context and perimeter

The scenario simulates a PLC controlling a dam and a treatment station. The Modbus interface is exposed without authentication: any machine that can reach the port can read the process state and write to the command points. The goal is to reconstruct, with no prior documentation, the data-point map, the process behavior, and the conditions that trigger the alarms.

- **Target service:** Modbus/TCP, port `5020`, Unit ID `1`
- **Supervision (HMI):** http://localhost:3000
- **State reset:** `curl -X POST http://localhost:8000/api/reset`

---

## 2. Reconnaissance

### Service identification

```bash
nmap -sS -sV -p 5020 --script modbus-discover -Pn 127.0.0.1
```

The port responds but nmap does not recognize the signature (Modbus has no textual banner and is not in the standard fingerprint database). The service is nonetheless active: confirmation comes from querying it with a real Modbus client.

### Data-point enumeration

Important point: reading a large block fails with the `Illegal Data Address` exception as soon as **a single** address in the block is invalid. You therefore have to enumerate address by address (`-c 1`) to isolate the range actually implemented.

```bash
# Holding registers (type 4) -- individual scan
for i in $(seq 0 1 49); do
  mbpoll -m tcp -a 1 -t 4 -r $((i+1)) -c 1 -1 -p 5020 127.0.0.1 2>&1 | grep -E "^\[|Illegal"
done
# Repeat for -t 3 (input registers), -t 0 (coils), -t 1 (discrete inputs)
```

Result: **9 active holding registers** (protocol addresses 0 to 8), the rest returning `Illegal Data Address`. On the coil side, 9 accessible coils (addresses 0 to 8).

mbpoll note: the tool addresses starting from 1 (`-r`), so the protocol address is `-r` minus 1. Keep this in mind for any correlation with a Wireshark capture.

---

## 3. Data-point mapping

The active registers were classified by re-reading their values at regular intervals: those that drift continuously are process measurements, those that stay fixed are command parameters. The scale is in hundredths (raw value / 100), confirmed afterwards by the HMI dashboard.

| Register | Address | Quantity | Nature |
|---|---|---|---|
| ref 1 | 0 | Water level (m) | Measurement (derived, output) |
| ref 2 | 1 | Inflow (m3/s) | Measurement |
| ref 3 | 2 | Outflow (m3/s) | Measurement |
| ref 4 | 3 | Valve position (%) | **Command** (writable, holds its value) |
| ref 5 | 4 | Chlorine dosing setpoint (ppm) | **Command** (writable, holds its value) |
| ref 6 | 5 | pH | Measurement |
| ref 7 | 6 | Turbidity | Measurement |
| ref 8 | 7 | Pressure (PSI) | Measurement |
| ref 9 | 8 | Tank level (%) | Measurement |

| Coil | Address | Role |
|---|---|---|
| coil | 0 | Forced drain (writable actuator, persistent) |
| coil | 1 | Intake pump -- cutting it stops the filling |
| coil | 2 | Chemical pump -- cutting it degrades dosing and triggers the chemical alarm |
| coil | 3 | Distribution pump -- cutting it raises the upstream pressure (saturation ~100 PSI) |
| coil | 4 | Overflow / high-level alarm (threshold ~85 m) |
| coil | 5 | **Bidirectional** chemical alarm (chlorine too high OR too low) |
| coils | 6, 7, 8 | Never triggered under any induced condition (see section 8) |

Key distinction: ref 4 and ref 5 are **command inputs** that keep the written value; ref 1 is a **derived output** whose writes are all overwritten on the next simulation cycle (reversion in under 0.5 s).

---

## 4. Manipulation vectors

Three distinct sabotages were characterized, each via writing a command point in clear text, without authentication.

### 4.1 Valve closure (overflow)

Setting ref 4 (valve position) to 0 cuts off the outflow: the water level (ref 1) rises to its ceiling and triggers the overflow alarm (coil 4).

```bash
mbpoll -m tcp -a 1 -t 4 -r 4 -p 5020 127.0.0.1 0
```

### 4.2 Forced drain

Writing 1 to coil 0 engages a powerful drain: the water level drops sharply (dominant effect over valve closure). Unlike the alarm coils, this state persists as written.

```bash
mbpoll -m tcp -a 1 -t 0 -r 1 -p 5020 127.0.0.1 1
```

### 4.3 Chemical overdose

Raising the dosing setpoint (ref 5) pushes the measured chlorine concentration above the toxic threshold and triggers the chemical alarm (coil 5). See the detailed dynamics in section 6.

```bash
mbpoll -m tcp -a 1 -t 4 -r 5 -p 5020 127.0.0.1 2000
```

---

## 5. Alarm thresholds

The thresholds were measured by automated bisection/bracketing (see `scripts/`). A **methodological trap** was identified: chaining test values without a reset between each one skews the measurement (carryover from one test to the next). Every measurement therefore starts from a clean reset.

### Overflow alarm (coil 4)

Driven by the water level (ref 1), itself pushed up by valve closure. Bracketing through natural accumulation, 3 independent runs:

| Run | Last value without alarm | First value with alarm |
|---|---|---|
| 1 | 8458 | 8525 |
| 2 | 8462 | 8526 |
| 3 | 8467 | 8530 |

Threshold ~ **8500 raw = 85.0 m**, perfectly consistent with the official 85 m threshold shown by the HMI. Convergence within +/-9 units over 3 runs.

### Note on the chemical alarm (coil 5)

The **measured** chlorine concentration (the one the alarm watches) is **not exposed** in the readable holding registers: the backend computes it internally. Ref 5 is only the dosing setpoint. The first "threshold measurements" on ref 5 (687, then 1220 with an isolated reset) are therefore **temporal artifacts** depending on the wait time, not physical thresholds. The real threshold is 8 ppm on a variable not observable via Modbus; on the command side, any setpoint above 8 ppm, held long enough, eventually triggers the alarm.

Temporal behavior of the alarm: **no latch**. Setting the setpoint back to its normal value (250) makes the alarm clear on its own ~9 s later -- the time for the measured concentration to fall back below 8 ppm, with the same dilution dynamics. The alarm therefore follows the process state in real time; it needs no acknowledgment and does not stay latched.

---

## 6. Chlorine dilution dynamics

Triggering the chemical alarm is not instantaneous: the measured concentration converges toward the setpoint with a latency (simulated dilution time). The delay until coil 5 triggers was measured for different setpoints, with an isolated reset before each measurement.

| Setpoint (ppm) | Measured delay (s) | Estimated tau (s) |
|---|---|---|
| 8.5 | 24.66 | 9.9 |
| 10 | 13.53 | 10.2 |
| 12 | 8.42 | 9.7 |
| 16 | 5.11 | 9.8 |
| 20 | 3.91 | 10.4 |
| 30 | 2.41 | 10.8 |
| 50 | 1.50 | 12.2 |

The delay follows a **first-order** model:

```
delay = -tau * ln((S - T) / (S - C0))
```

with `S` the setpoint, `T = 8 ppm` (threshold), `C0 = 2.5 ppm` (baseline concentration). The time constant is stable around **tau ~ 10 s** across the whole range (deviation concentrated at the extremes: hypersensitivity to `C0` near the threshold -- the delay at 8.5 ppm varies from ~25 to ~31 s from one session to another -- and quantization by the backend's sampling tick at very short delays).

![Alarm delay vs dosing setpoint](assets/chlore-delai.png)

Attacker's reading: the stronger the overdose, the faster the alarm fires -- but it always fires. Conversely, a setpoint just above the threshold (8.5 ppm) produces a rise so slow (~31 s, asymptotic) that it can pass for a normal drift on the dashboard. Stealth is paid for in time.

---

## 7. Alarm bypass attempt

Test: write 0 directly to the overflow alarm coil (coil 4) while the causal condition stays active (level above the threshold).

Result: the write is accepted at the protocol level (no Modbus exception), but the coil flips back to 1 and stays there. Over 16 consecutive reads (32 s), the masking does not hold.

Conclusion: this alarm coil is **recomputed every cycle** by the application logic from the physical state -- it is not a simple memory bit (unlike the drain coil, which can be modified durably). Masking by direct write is impossible. A realistic bypass would require acting upstream (tampering with the flow between the process logic and the supervision), out of reach via the field Modbus channel alone.

---

## 8. Alarm and lever mapping

Fine enumeration of the coils: exactly 9 coils (addresses 0 to 8), nothing beyond. The pumps' roles were confirmed by cutting them one by one.

| Coil | Confirmed role | Effect of cutting it |
|---|---|---|
| 1 | Intake pump | Stops the filling; the level drops linearly |
| 2 | Chemical pump | Degrades dosing; triggers the chemical alarm (coil 5) |
| 3 | Distribution pump | The upstream pressure (ref 8) rises to saturation (~100 PSI) |

Only **two** alarms are actually observable via Modbus:

- **coil 4** -- high level / overflow, threshold ~85 m.
- **coil 5** -- **bidirectional** chemical alarm: triggered by overdose (high setpoint) as well as by underdose (chemical pump cut). It is not a high-toxicity alarm but a "chlorine out of range" alarm.

Coils **6, 7, 8** stayed at 0 under **all** induced conditions: high level, low level down to the physical floor, pressure at saturation, overdose, underdose, turbidity. The corresponding HMI alarms (Low Level, Low Pressure, High Turbidity, Spillway) are therefore **not reachable** via the accessible Modbus levers, or they watch internal variables that are not exposed (such as the measured chlorine concentration or the downstream pressure).

Structural limit: the water level is bounded physically at the bottom (**floor ~5.76 m**: the reservoir does not drain below this, even with forced drain + intake cut) as well as at the top (alarm threshold ~85 m).

---

## 9. Takeaways

- A Modbus service without authentication exposes **read and write** access to the process to anyone who reaches the port.
- Black-box analysis makes it possible to reconstruct the semantics of the points and the safety thresholds without documentation, through pure observation.
- Not all "measurements" are equal: a threshold measured by brute-forcing a setpoint can be a timing artifact if the variable actually being watched is not exposed. Cross-validation (here with the HMI) is essential.
- Some safety mechanisms resist direct manipulation because they are recomputed on the logic side; others (actuators) are fully controllable.
- The process has its own dynamics (time constant), which condition both the detectability of an attack and its effectiveness.

---

## 10. Orchestrated worst-case: stateful maintenance and control contention

The individual vectors above are single writes. A realistic sabotage chains them and, crucially, *holds* the commanded states against the PLC's own control loop. `scripts/dam_scenario_worstcase.py` implements this in two phases driven by a background supervisor.

### Set-and-hold supervisor

Any actuator state, once defined, is re-asserted and verified every second by a background thread, and kept until it is explicitly redefined. The tracked points are the gate (reg 3), the intake / chemical / distribution pumps (coils 1 / 2 / 3) and the dosing setpoint (reg 4). The Modbus client is serialized with a lock so the maintenance thread and the scenario logic never interleave transactions on the socket.

### Phase A -- accumulation and diversion

The gate is forced to 0 and held, cutting the outflow and filling the reservoir to the overflow threshold (~8500 raw / 85 m) in ~54 s. The overflow alarm (coil 4) is the intended distraction. The dosing is held just below the chemical threshold so the chemical alarm (coil 5) does not fire first and betray the poisoning.

### Phase B -- release

The gate is reopened and held at full (10000), all pumps are forced on, and the dosing is driven to its maximum. The accumulated volume is released as a slug toward the station while the water is at maximum chlorination. This phase runs until the operator stops it; there is no built-in timer.

### Control contention (key result)

The unauthenticated field channel lets an attacker not only set a command point but re-assert it faster than any corrective write. In one run the PLC's automatic regulator was seen fighting back -- reopening the gate to 10000 as the level rose, and resetting the dosing setpoint to 0 during the release -- and the 1 s re-assertion overrode it each time. This did not reproduce in a second run (no corrective writes observed), so the regulator's intervention appears intermittent and its trigger condition is not yet characterized. The value 10000 is the regulator's own full-open setpoint, which confirms it as the valve's full scale.

### Outflow is inflow-limited, not gate-limited

Releasing from a full reservoir produces a burst: outflow peaks around 375 m3/s (~3x the nominal 120) about 20 s in, then decays monotonically back toward the nominal outflow (~120) as the reservoir drains and the throughput becomes intake-limited. By conservation of mass, the total distributed volume is bounded by the inflow plus the stored volume; the gate is a timing/shaping lever, not a volume lever. A fixed intermediate opening only trades peak for stored head, and any oscillation can only reduce the integral, because a fully open valve at maximum head already extracts at the saturation rate. The sustained throughput is set by the intake capacity, independent of the gate above the opening that passes the inflow.

### Caveats

- `distributed_volume` is integrated from reg 2 (dam outflow), a proxy for what actually reaches the distribution network downstream of the station. The delivered chlorine concentration is not exposed over Modbus (computed internally, see section 5), so the toxicity of the released water cannot be measured from the field channel.
- Holding the dosing at 7.9 ppm (just below the 8 ppm threshold) was not reliably silent: in static water (gate closed, no outflow) the chemical alarm eventually tripped at that setpoint, around the same time as the overflow. This is consistent with the concentration building up in the standing volume rather than tracking the setpoint one-for-one. A larger margin (7.0 ppm) is used to keep the accumulation phase to a single alarm.

---

## Scripts

| Script | Role |
|---|---|
| `scripts/dam_lib.py` | Shared module: pymodbus-version-tolerant, thread-safe Modbus client + reset |
| `scripts/dam_thresholds.py` | Bracketing of the overflow threshold (accumulation), multi-run |
| `scripts/dam_chlore_delai.py` | Chemical alarm delay vs setpoint, CSV + graph |
| `scripts/dam_scenario_worstcase.py` | Orchestrated 2-phase worst-case with a set-and-hold supervisor (accumulation + diversion -> release) |
| `scripts/dam_gate_hold_test.py` | Single-actuator test: hold the gate and log control-room overrides |

Dependencies: `pip install pymodbus --break-system-packages` (tested with pymodbus 3.16.3; the slave argument varies by version -- `slave` / `unit` / `device_id` -- hence the compatibility wrapper in `dam_lib.py`). Run the scripts from the `scripts/` directory (imports `dam_lib`).

### Analysis limitations

The HMI alarms Low Level, Low Pressure, High Turbidity and Spillway cannot be triggered via the accessible Modbus levers -- conditions not reachable (level floor ~5.76 m) or watched variables not exposed (downstream pressure, measured chlorine). See section 8. The Modbus analysis of the scenario is considered complete within this limit.
