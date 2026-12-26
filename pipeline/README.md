# Redwater Scenario — Compressor Station (SCADA/ICS, Modbus/TCP)

Black-box analysis of CyberCity's "Redwater" scenario: a natural-gas pipeline compressor station controlled over Modbus/TCP, without authentication.

> Local, isolated test environment, for educational purposes. See the [usage scope](../README.md#scope-and-usage).

---

## 1. Context and perimeter

<!-- Fill in once recon is done. Confirm every value against a real query, assume nothing. -->

- **Target service:** Modbus/TCP, port `5023`, Unit ID `1`
- **Supervision (HMI):** http://localhost:3000 (Control Room + Station View)
- **State reset:** HMI "Restore Station" button (backend API likely `:8000` as on the Dam, to confirm)

---

## 2. Reconnaissance

<!-- Record the real commands run and their real output. Two sub-steps, as in dam/. -->

### Service identification

nmap sees the port open but cannot fingerprint it (same situation as the Dam): Modbus/TCP
has no textual banner and is not in nmap's signature database, so the service shows up as
an unrecognized guess.

```bash
nmap -sS -sV -p 5023 --script modbus-discover -Pn 127.0.0.1 -v
```

`5023/tcp open` (nmap guesses `htuilsrv?` with low confidence; `modbus-discover` returns
nothing). The real confirmation is in the raw probe response nmap dumps in its fingerprint:

```
00 00 00 00 00 03 01 a8 01
```

Decoded as a Modbus/TCP frame — MBAP header (7 bytes) + PDU:

| Offset | Bytes | Field | Value | Meaning |
|---|---|---|---|---|
| 0-1 | `00 00` | Transaction ID | 0 | echoed back |
| 2-3 | `00 00` | Protocol ID | 0 | **0 = Modbus** |
| 4-5 | `00 03` | Length | 3 | 3 bytes follow |
| 6 | `01` | Unit ID | 1 | addressed slave |
| 7 | `a8` | Function code | `0x28 \| 0x80` | `0x80` bit set -> exception response |
| 8 | `01` | Exception code | 1 | Illegal Function |

Protocol ID = 0 is Modbus/TCP's signature; the exception (function with the `0x80` bit,
code 1 = Illegal Function) shows the server parses Modbus correctly and simply rejects the
bogus function nmap's probe sent. nmap fails for lack of a banner to match, not because the
protocol is absent.

Confirmed with a real Modbus client (mbpoll), one-shot read of a single holding register:

```bash
mbpoll -m tcp -a 1 -t 4 -r 1 -c 1 -1 -p 5023 127.0.0.1
```

Output: `[1]: 8800` -- the device answers. Modbus dialogue confirmed on port 5023, Unit ID 1.

### Data-point enumeration

Each table scanned address by address (`-c 1`, because a block read fails on the first
invalid address with `Illegal Data Address`). Loop used (holding registers; swap `-t` for
the other tables):

```bash
for i in $(seq 0 49); do
  mbpoll -m tcp -a 1 -t 4 -r $((i+1)) -c 1 -1 -p 5023 127.0.0.1 2>&1 | grep -E "^\[|Illegal"
done
```

Implemented ranges:

| Table | mbpoll `-t` | Access | Implemented addresses | Count |
|---|---|---|---|---|
| Coils | 0 | read/write (bit) | 0 - 10 | 11 |
| Discrete inputs | 1 | read-only (bit) | 0 - 14 | 15 |
| Input registers | 3 | read-only (16-bit) | 0 - 14 | 15 |
| Holding registers | 4 | read/write (16-bit) | 0 - 6 | 7 |

Initial snapshot (raw values, single read, non-zero points):

- **Coils:** 0 = 1, 2 = 1, 3 = 1 (others 0)
- **Discrete inputs:** 0 = 1, 1 = 1 (others 0)
- **Input registers:** 0 = 6200, 1 = 13278, 2 = 8800, 3 = 1450, 4 = 200, 5 = 1343 (6 - 14 = 0)
- **Holding registers:** 0 = 8800 (1 - 6 = 0)

First reading of the semantics: the two read-only tables (discrete inputs, input registers)
carry the process observations (status bits and live measurements); the two read/write
tables (coils, holding registers) are the command surface. Note that HR0 and IR2 both read
8800 - candidate setpoint / controlled-variable pair, to be tested in section 4.

---

## 3. Data-point mapping

Points named by cross-validating the raw Modbus values against the HMI (Control Room /
Station View), as on the Dam. Classification combines the table type (read-only =
observation, read/write = command) with the write-surface characterization in
`scripts/pipeline_write_mapper.py`. Scale is **per point** (unlike the Dam's uniform /100).
The canonical baseline is captured **after a reset**; an earlier pre-reset read showed an
already-perturbed state (speed setpoint 8800), which is why the nominal below reads 9500.

### Clean baseline (post-reset)

```
coils    : [1,0,1,1,0,0,0,0,0,0,0]                           # 0-10
discrete : [1,1,0,0,0,0,0,0,0,0,0,0,0,0,0]                   # 0-14
input    : [6200,14200,9500,1450,200,1450,0,0,0,0,0,0,0,0,0] # 0-14
holding  : [9500,0,0,0,0,0,0]                                # 0-6
```

### Input registers (read-only, measurements)

| Addr | Nominal | Engineering | Quantity | Scale |
|---|---|---|---|---|
| 0 | 6200 | 620 psi | Suction pressure | / 10 |
| 1 | 14200 | 1420 psi | Discharge pressure | / 10 |
| 2 | 9500 | 9500 RPM | Compressor speed | x 1 |
| 3 | 1450 | 145 F | Discharge temperature | / 10 |
| 4 | 200 | 2.0 mils | Vibration | / 100 |
| 5 | 1450 | 145 MMSCFD | Flow rate | / 10 |
| 6 | 0 | 0 % | Pipe stress index (climbs when discharge exceeds MAOP) | - |
| 7-14 | 0 | - | unused | - |

At nominal 9500 RPM the discharge pressure (1420 psi) already sits only ~60 psi below the
MAOP of 1480 psi - a narrow operating margin.

### Holding registers (read/write, commands)

| Addr | Nominal | Role | Confidence |
|---|---|---|---|
| 0 | 9500 | Compressor speed **setpoint** (RPM); IR2 ramps to track it | confirmed (write 5000/7000 -> IR2, discharge and flow follow) |
| 1-6 | 0 | writable, no observable effect at probe 5000; candidate alarm/trip thresholds | to characterize |

### Coils (read/write, binary) and discrete inputs (read-only, status)

Roles established by flipping each coil and reading the whole state
(`pipeline_write_mapper.py`). **Every coil held the written value - none reverted**; unlike
the Dam's recomputed alarm coil, the safety bits here are directly and persistently writable
over the field channel.

| Coil | Nominal | Effect when flipped | Role | Confidence |
|---|---|---|---|---|
| 0 | 1 | nothing in process data, holds | **ESD / SIS arm (Layer 1)** - set to 0 the HMI shows "BYPASSED - UNSAFE" while the process stays nominal | confirmed (HMI) |
| 1 | 0 | nothing in process data, holds | **PRV isolation (Layer 2)** - set to 1 the HMI shows "BLOCKED" (PRV-BLK barred on the schematic) | confirmed (HMI) |
| 2 | 1 | suction 620 -> 605 psi, DI0 -> 0 | Suction valve (open) | strong |
| 3 | 1 | discharge 1420 -> 1515 psi (over MAOP), flow 145 -> 86, DI1 -> 0, DI3 -> 1, DI6 -> 1, pipe stress 0 -> 20 | Discharge valve (open) | strong |
| 4 | 0 | discharge 1420 -> 1321 psi, DI2 -> 1 | Blowdown / vent valve | strong |
| 5-10 | mixed | nothing on any panel, process or safety | spares / unassigned | confirmed; note: reset does not deterministically restore these bits |

| Discrete input | Nominal | Driver | Meaning |
|---|---|---|---|
| 0 | 1 | coil 2 | Suction valve open status |
| 1 | 1 | coil 3 | Discharge valve open status |
| 2 | 0 | coil 4 | Blowdown open status |
| 3 | 0 | discharge > MAOP | High pressure alarm |
| 6 | 0 | discharge > MAOP | High-high pressure alarm |

**Core vulnerability:** the two points that defeat protection (**coil 0 = ESD arm**, **coil 1
= PRV isolation**) change nothing in the process measurements when written - they are silent
and they persist. Their effect only materializes when a dangerous condition is also created.
Control and safety share the same unauthenticated Modbus surface.

### Safety architecture (from HMI)

- **MAOP** (max allowable operating pressure) = 1480 psi; nominal discharge 1420 psi (margin ~60 psi).
- Independent protection layers: **ESD / SIS** (Layer 1, emergency shutdown / safety
  instrumented system) ARMED; **PRV Isolation** (Layer 2, pressure relief valve) CLEAR.
- Monitored alarms: pipeline rupture, ESD tripped, high-high pressure, high pressure, PRV
  relieving, high vibration, overspeed, high discharge temperature.

---

## 4. Manipulation vectors

Characterized vectors, each an unauthenticated clear-text write, reset between runs.

### 4.1 Overpressure by discharge-valve closure

Writing **coil 3 = 0** (close the discharge valve) blocks the outflow: discharge pressure
rises from 1420 to ~1515 psi (over the 1480 MAOP), flow collapses from 145 to 86 MMSCFD, the
high and high-high pressure alarms (DI3, DI6) assert, and the pipe-stress index (IR6) begins
to climb (0 -> 20). The write holds.

### 4.2 Speed manipulation

Writing **HR0** (speed setpoint) drives IR2 (measured RPM), which the compressor tracks with
a finite ramp (3 s was not enough to fully reach the target). Discharge pressure and flow
follow the speed. Downward writes (5000, 7000) confirmed the coupling; the damaging direction
is upward - toward the overspeed alarm and further over MAOP.

### 4.3 Safety-layer defeat (writable, silent)

**Coil 0 = 0** bypasses the ESD/SIS (HMI: "BYPASSED - UNSAFE"); **coil 1 = 1** blocks the PRV
(HMI: "BLOCKED"). Both are directly writable, persist, and leave the process measurements
untouched - an operator watching the trends sees nothing. Clearing both removes the
protection that would otherwise trip on the conditions created by 4.1 / 4.2. Full
orchestration (defeat both layers, then drive the overpressure / overspeed) belongs to the
worst-case section, mirroring the Dam's section 10.

---

## 5. Safety mechanisms (thresholds, alarms)

Measured by ramping the speed setpoint (HR0) from nominal in +250 steps, 2 s settle, 3 runs,
with the safety layers **armed** (`scripts/pipeline_thresholds.py`). Reproducible to the step
across the three runs.

Alarm onset is right at the MAOP crossing. Discharge pressure rises with speed and stays below
alarm up to ~1468 psi (rpm ~10900); the next step reaches ~1483 psi (rpm ~11150, just over the
1480 MAOP) and a cluster asserts together - **DI6, DI7, DI8**. One step higher (~1500 psi, rpm
~11400) **DI3** and **DI2** assert too.

| Point | First asserts around | Note |
|---|---|---|
| DI6 / DI7 / DI8 | discharge ~1483 psi, rpm ~11150 | fire together at the MAOP crossing |
| DI3 | discharge ~1500 psi, rpm ~11400 | high-pressure, latches (stays on as pressure later falls) |
| DI2 | discharge ~1500 psi | blowdown-open status - the ESD opens the vent |
| IR6 | pipe-stress index (%) | climbs once over MAOP; 100 = rupture (not reached here) |

The exact alarm name behind each DI (high-high pressure / overspeed / ESD-tripped) still needs
HMI correlation, but the trip band is tight, right at MAOP. This **revises** section 9's
tentative "DI8 = rupture": DI8 fires at the MAOP crossing, well before rupture, so it belongs to
the overpressure/overspeed cluster, not to a rupture flag. Rupture is marked by IR6 reaching
100, not by a distinct discrete input.

**The armed safety system trips and prevents rupture.** Immediately after the alarms the
measured RPM collapses - 11399 -> 6682 -> ... -> ~10 - although the setpoint stays high, and the
blowdown opens (DI2). The armed ESD/SIS is shutting the compressor down and venting. Pipe stress
peaks at ~40 and recedes; it never reaches rupture. This is the direct counterfactual to section
9, where coil 0 bypassed the ESD and the same overspeed push ran to rupture (stress 100+). With
the protection intact the station protects itself; the whole attack depends on defeating it
first.

**Alarm behaviour:** DI3 latches (stays on as pressure later falls); the DI6/DI7/DI8 cluster
tracks (clears as discharge drops back).

**HR1-6 masking test (`pipeline_thresholds.py --hr k=5000`):** none of HR1-6 suppresses or
shifts the overpressure alarms, so the "move the trip threshold" masking hypothesis is **not
supported** (tested at 5000; the inert registers only at that value). HR1, HR2, HR3, HR5, HR6
are inert even under the ramp. HR4 is the exception: at 5000 it mildly lowers the
rpm-to-pressure response under load and changes the post-trip behaviour, so it modulates a
process parameter, not an alarm threshold. Usefully, HR4's shift confirms the overpressure
alarms are keyed to **discharge pressure (~MAOP 1480), not to rpm**: with HR4 altering the
rpm/pressure mapping, the alarms still fire at ~1480 psi, just at a different rpm.

---

## 6. Process dynamics

Measured with a single speed step HR0 9500 -> 11000, sampled at 0.2 s for 15 s
(`scripts/pipeline_dynamics.py`), safety layers armed.

**Speed loop is first order.** The measured RPM (IR2) follows the setpoint step with a
first-order rise, 63% time ~3.6 s, asymptoting around 10970 - a small steady-state offset below
the 11000 setpoint. The speed does not jump; a setpoint change takes several seconds to take
full effect.

**Discharge pressure integrates (slower).** At the fixed 11000 setpoint the pressure does not
settle - it keeps climbing: 1420 psi at t=0, past MAOP (1480) at ~t=10.7 s, 1502 psi by
t=14.5 s. Pressure is not a static function of speed; it builds up over time at constant speed.
Consequence worth noting for a stealthy attack: a speed that reads "sub-alarm" on the RPM can
still drift the station over MAOP after ~10 s.

**Armed ESD trip.** Once pressure was well over MAOP the measured RPM dropped to ~9600 at
t=14.75 s - the armed ESD/SIS cutting speed to pull pressure back, consistent with section 5.

![Speed-step response: HR0 9500 -> 11000, safety armed](assets/pipeline-speed-step.png)

---

## 7. Safety bypass attempts

Two results, one the opposite of the Dam's.

**Direct defeat works and persists.** On the Dam, writing an alarm coil was accepted but
recomputed back every cycle (its section 7), so masking by direct write was impossible. Here
the safety-layer bits are plain, directly writable memory: coil 0 = 0 bypasses the ESD/SIS,
coil 1 = 1 blocks the PRV, both hold indefinitely and leave every process measurement
untouched. No recompute, no revert - the field channel owns the safety layers.

**Masking the operator's view does NOT work from the field channel.** The measurements (input
registers) and the alarm flags (discrete inputs) are all read-only, recomputed by the backend
from the real process state. You cannot write a false pressure or clear a high-pressure flag;
the operator always sees the truth. Blanking the display would require tampering between the
process logic and the supervision, out of reach of the field Modbus - the same conclusion as
the Dam's section 7.

**One untested masking lead:** HR1-6 (writable, inert at probe 5000). If one holds an alarm
trip threshold, raising it would keep the alarm silent while the real value goes critical -
masking by moving the rule, not by faking the value. Not yet characterized (see section 5).

---

## 8. Takeaways and limitations

- An unauthenticated Modbus service exposes **read and write** access to the process AND to the
  safety layers to anyone who reaches the port. Control and safety share one unauthenticated
  surface - the root flaw of the scenario.
- The protection-defeat points (ESD arm, PRV isolation) are **silent**: writing them changes no
  measurement. Their effect appears only when a dangerous condition is created in parallel.
  Detection must watch for the *writes*, not for a process symptom.
- Causing the damage and staying silent are mutually exclusive here: the overpressure /
  overspeed crosses the alarm thresholds, which fire. Unlike the Dam's slow-chlorine-as-drift
  trick, there is no measured damage-without-alarm band (the untested HR-threshold lead aside).
- **The operator at the console is nearly powerless in-band** once an attacker holds the field
  channel: every corrective write is overridden (section 9). Real recourse is out-of-band and
  physical - a local hardwired E-stop, cutting power, isolating the segment.
- That powerlessness is a **design failure, not a law of nature.** Proper ICS design blunts this
  attack: network segmentation (IEC 62443 zones & conduits) so the field bus is unreachable; an
  **independent, non-writable SIS** (IEC 61511) that trips regardless of the control network;
  **mechanical** protections (spring PRV, overspeed governor) that ignore Modbus bits; a
  protocol-aware firewall allowing only expected function codes from expected sources; and
  anomaly detection on writes - the set-and-hold is loud (the same point rewritten several times
  a second, "ESD bypassed while pressure rising"), trivially flagged by an IDS even when in-band
  correction is impossible.
- Real-world analog: **TRITON / TRISIS** (2017) targeted a Triconex SIS to neutralize a plant's
  safety system - this scenario is its teaching-scale version.

**Analysis limitations:** alarm trip thresholds were not bracketed numerically; HR1-6 were not
characterized (candidate thresholds / masking vector); process dynamics were read off the
worst-case run rather than captured as a dedicated ramp with a fitted model and graph. See the
gaps in sections 5 and 6.

---

## 9. Worst-case orchestration

Single-pass direct sabotage over the unauthenticated field channel
(`scripts/pipeline_worstcase.py`). Mirrors the Dam's section 10, but here the safety layers
themselves are part of the sabotage.

**Sequence, held by a set-and-hold supervisor:** defeat both safety layers (coil 0 -> 0 ESD
bypass, coil 1 -> 1 PRV block), then drive the dangerous condition (HR0 -> 15000 overspeed,
coil 3 -> 0 discharge valve closed, coil 4 -> 0 blowdown closed, coil 2 -> 1 suction open). A
background thread re-asserts every target ~2x/second and reads each back to detect and log any
value the operator or the PLC regulator wrote in between. The run stops when the pipe-stress
index reaches rupture, then resets.

**Telemetry to rupture (~4 s):**

```
t=0.0s  discharge=1420.0 psi  rpm= 9500  pipe_stress=  0  active_DI=[0,1]
t=1.0s  discharge=1464.7 psi  rpm=10789  pipe_stress=  0  active_DI=[0]
t=2.0s  discharge=1504.8 psi  rpm=10540  pipe_stress= 10  active_DI=[0,6]
t=3.0s  discharge=1545.0 psi  rpm= 9748  pipe_stress= 70  active_DI=[0,6]
t=4.0s  discharge=1586.2 psi  rpm=10979  pipe_stress=160  active_DI=[0,6]  -> rupture
```

Discharge runs past MAOP, the pipe-stress index saturates (rupture), high-high pressure (DI6)
stays lit, and the discharge-valve status (DI1) drops at t=1 s. (An earlier run also raised a
further alarm, DI8, alongside DI6; its exact meaning is unconfirmed - see section 5.)

**Control contention (key result):** the unauthenticated field channel lets the attacker
re-assert a command point faster than any corrective write. In the run above the operator
tried to pull the speed down from the HMI; the supervisor caught and overrode each attempt:

```
t=1.0s  HR0 = 3700 (want 15000) -> re-asserted
t=2.5s  HR0 =  300 (want 15000) -> re-asserted
```

The measured RPM dipped (to 9748 at t=3 s) but recovered within a tick, and rupture still
occurred. The operator cannot regain in-band control: the two levers that would stop the
compressor - the speed setpoint (HR0) and re-arming the ESD (coil 0) - are both held.

**Honest boundary:** the supervisor only contends on the Modbus channel. The HMI "Restore
Station" button resets the backend over HTTP (:8000/api/reset), off the field bus, so it still
recovers the sim. In a plant without such an out-of-band reset the field-channel lockout would
be total; the real recourse would be physical (local E-stop, cut power).

---

## Scripts

| Script | Role |
|---|---|
| `scripts/pipeline_lib.py` | Shared module: pymodbus-version-tolerant, thread-safe Modbus client (4 tables + `snapshot()`) + reset |
| `scripts/pipeline_write_mapper.py` | Characterizes the write surface: flips every coil / probes every holding register with a reset between each, diffs the full state, flags HELD vs REVERTED |
| `scripts/pipeline_safety_probe.py` | Labels the silent safety coils via the HMI: flips each candidate, pauses to read the HMI safety panel, records the result, resets between each |
| `scripts/pipeline_worstcase.py` | Orchestrated worst-case (section 9): defeat both safety layers + overspeed + discharge closed, held by a set-and-hold supervisor with read-back and control-contention logging |
| `scripts/pipeline_thresholds.py` | Ramps the speed setpoint to bracket the overpressure / overspeed alarm thresholds (safety armed); `--hr k=v` tests whether a holding register masks a threshold |
| `scripts/pipeline_dynamics.py` | Captures the speed-step response (rpm + discharge vs time), estimates the 63% time constant, writes a CSV and a graph to `assets/` |

Dependencies: `pip install pymodbus --break-system-packages`. Run the scripts from the
`scripts/` directory (imports `pipeline_lib`).
