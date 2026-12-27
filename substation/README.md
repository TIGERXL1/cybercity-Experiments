# Copperline Scenario — Electrical Substation (SCADA/ICS)

Black-box analysis of CyberCity's "Copperline" scenario: an electrical substation.

> Local, isolated test environment, for educational purposes. See the [usage scope](../README.md#scope-and-usage).

---

## 1. Context and perimeter

- **Target service:** IEC 60870-5-104 (IEC 104) telecontrol, TCP port `5022`, no authentication
- **Supervision (HMI):** http://localhost:3000 (Copperline view; deliberately not used for identification - field-channel-only recon)
- **State reset:** backend `:8000/api/reset` (as on dam / pipeline, to confirm)

---

## 2. Reconnaissance

### Service identification

`nmap -p 5000-5100` finds the outstation on **5022/tcp** (nmap's "mice" label is only the
`/etc/services` name for that port number, not real detection). `nmap -sV` returns `mice?`
with no fingerprint: the service is **silent on connect** and waits for a framed handshake. The
ICS NSE scripts produce nothing either - they are **port-pinned** (modbus-discover -> 502,
iec-identify -> 2404, s7-info -> 102, enip-info -> 44818), so on 5022 their portrule is false
and they never run.

Identified from the field channel alone (no HMI), with a multi-protocol knocker
(`scripts/ics_probe.py`) that sends each candidate handshake and reads the raw reply. Only one
answers:

```
sent (IEC 104 STARTDT act):  68 04 07 00 00 00
recv:                        68 04 0b 00 00 00
```

Decoded as an IEC 60870-5-104 APCI frame: `68` = start byte (the protocol signature), `04` =
length of the control field, `0b 00 00 00` = **STARTDT confirmation** (we sent STARTDT
activation `0x07`, the outstation replied `0x0b`). The field channel speaks **IEC 60870-5-104
on TCP 5022, unauthenticated**.

### Data-point enumeration

IEC 104 has no address scan: the client sends a General Interrogation (type 100, COT 6) and the
outstation returns its current points. From-scratch client (`scripts/substation_lib.py` +
`scripts/substation_enum.py`), common address CA=1. 24 information objects:

| IOA | Type | Count | Current state |
|---|---|---|---|
| 1 - 7 | M_DP_NA_1 double-point | 7 | all ON / closed - circuit breakers |
| 101 - 105 | M_SP_NA_1 single-point | 5 | all 1 / on - protection relays |
| 300 | M_SP_NA_1 single-point | 1 | 0 - status / alarm flag |
| 201 - 211 | M_ME_NC_1 short float | 11 | measurements: 201 = 60.001 Hz (frequency), 206 = 0.972, others voltages / currents / transformer loadings |

The enumeration is read-only. Mapping each float to its physical quantity is section 3 -
field-channel only (no HMI), so by value reasoning and by cause/effect once commands are
characterized.

---

## 3. Data-point mapping

Two passive captures (`scripts/substation_monitor.py`: one General Interrogation, then
listen-only on spontaneous reports, no polling) taken three minutes apart returned very
different pictures. The first caught the process mid-transient - breakers cycling open/closed,
analogs swinging; the second caught it settled at nominal. The point set is therefore a **live
process image**, not a static snapshot: the capture window decides what you see, so each run is
timestamped and no single reading is treated as "the" state.

All updates arrive as spontaneous reports (COT 3): the outstation pushes changes on its own, so
the mapping below is built entirely read-only, without a single write.

### Binary points (certain from object type)

- **IOA 1-7, double-point (M_DP_NA_1): 7 circuit breakers.** Value `2` = closed, `1` = open
  (IEC double-point encoding). Nominal: all closed. In the transient capture several cycled
  (IOA 5 and 6 toggled most).
- **IOA 101-105, single-point (M_SP_NA_1): 5 protection relays.** Binary, nominal `1`, static
  across both captures.
- **IOA 300, single-point: 1 status / alarm flag.** Nominal `0`, static.

### Analog measurements (M_ME_NC_1 short float)

Identities are inferred from nominal value, numeric band and dynamic behaviour only - no HMI,
no control issued yet. Confidence is marked explicitly.

| IOA | Nominal | Observed range | Read-only reading | Confidence |
|---|---|---|---|---|
| 201 | 60.001 | 58.2 - 60.3 | grid frequency (Hz); dipped under 60 during the transient | certain |
| 202 | 227.8 | 221 - 229 | a bus voltage (~230 level) | probable |
| 203 | 113.5 | 109 - 114 | a second bus voltage (~115 level), ratio ~2 vs 202 -> transformer LV side | probable |
| 204 | 190 | 45 - 190 | active power on a line / transformer (large swing under load) | hypothesis |
| 205 | 46 | static | never moved in-window; unclassified (reactive power or a setpoint) | low |
| 206 | 0.972 | static | power factor (cos phi), value in the typical 0.95 - 1.0 band | probable |
| 207 | 38 | 0 - 63 | feeder active power; **dropped to 0** in the transient | hypothesis |
| 208 | 38 | 0 - 95 | second feeder active power; same 0-drop behaviour | hypothesis |
| 209 | 67.9 | 65.9 - 68.0 | transformer loading (%) or temperature | hypothesis |
| 210 | 68.0 | 66.3 - 68.6 | second transformer loading / temperature (paired with 209) | hypothesis |
| 211 | 7.6 - 13.9 | up to 36.2 | fastest-changing channel (busiest reporter): a current or instantaneous load | hypothesis |

The one cause/effect link obtainable read-only: in the transient capture **207 and 208 fell to
0** while breakers were cycling, which is what a feeder power flow does when its breaker opens
and the feeder de-energizes. That ties those two floats to switched feeders, but which breaker
maps to which float is not yet pinned.

### Limit of read-only identification

Breakers, relays and the flag are certain by object type; frequency is certain by value;
voltages and power factor are probable by magnitude. The remaining floats (204, 205, 207-211)
stay hypotheses: separating them definitively means issuing a control and watching which float
responds - the active, detectable phase (section 4). Staying in the read-only posture, the
mapping stops here and carries the hypotheses forward.

The active cross-check in section 4 (a single breaker operation) later resolves most of these:
204, 209 and 210 are confirmed, 207/208 are shown to be coupled feeder powers, 205/206 stay flat
even under perturbation, and only 211 remains unidentified.

The per-breaker role map (section 5) finishes the job: 207 and 208 are two distinct bus-section
flows (a tie breaker splits them in opposite directions), 209 and 210 the two transformer
loadings, and 211 an aggregate stress metric that rises on any disturbance (largest on loss of a
source). Only 205 stays unclassified - a fixed rating or setpoint.

---

## 4. Manipulation vectors

### Breaker control (C_DC_NA_1 double command)

The breakers are not only monitored, they are **commandable on the same IOA** as their status
point. A double command (type 46) to IOA 5 is accepted with select-before-operate: the
outstation returns a positive activation confirmation to the **select** (S/E=1), then a second
positive confirmation to the **execute** (S/E=0). No authentication, no separate command address
range - the monitor address is the command address.

`scripts/substation_control.py` issues one OPEN, observes the effect, then issues CLOSE to
restore, and re-reads by GI to confirm. Opening breaker 5 is cleanly reversible (final GI:
IOA 5 back to ON). The status double-point did not emit a spontaneous OFF during the window;
the open is confirmed by the activation confirmation plus the coherent analog response, not by a
status report.

Effect of opening a single breaker (IOA 5), measured:

| IOA | Baseline | During OPEN | Reading |
|---|---|---|---|
| 201 frequency | 60.001 | 61.301 | **rises** - load shed, generation now exceeds demand |
| 202 bus voltage | 227.8 | 233.7 | rises - less load, less voltage drop |
| 203 bus voltage | 113.5 | 116.6 | rises (same cause) |
| 204 line power | 190.0 | 110.0 | **drops** - the active power that fed the disconnected load |
| 207 feeder power | 38.0 | 22.0 | drops partially |
| 208 feeder power | 38.0 | 22.0 | drops partially (tracks 207) |
| 209 transformer load | 68.0 | 66.9 | drops - less throughput |
| 210 transformer load | 68.0 | 66.9 | drops (tracks 209) |
| 211 | 7.6 | 23.6 | rises - inverse response, still unidentified |

This is the decisive mapping input. The signature - frequency up, voltages up, through-power
down - is the textbook response to **shedding load**: breaker 5 feeds a load, and removing it
leaves surplus generation. It confirms 201 as frequency, 202/203 as bus voltages, 204 as a
line/transformer active power, and 209/210 as transformer loadings (both tracked down together).
207 and 208 are coupled feeder powers that respond to topology, not one feeder per breaker. 205
and 206 did not move even under this perturbation (205 a fixed rating/setpoint, 206 a power
factor that held). 211 moved inversely and stays unidentified.

It also corrects the read-only guess: in the passive transient 207/208 fell to 0, which looked
like a single feeder de-energizing; under a controlled breaker-5 open they only fall partway, so
the grid model is **coupled** - one breaker redistributes flow across the whole network rather
than isolating one feeder.

### Detectability

This vector is the loud phase. A single breaker open drove a measurable frequency excursion
(+1.3 Hz) and a bus-voltage rise across the station - the kind of deviation an operator or
protection scheme alarms on immediately. Unlike the read-only GI, a control command is
attributable and visible in the process itself, independent of any network monitoring.

---

## 5. Safety mechanisms (thresholds, protections)

### Breaker roles (per-breaker open test)

Opening each breaker alone from nominal (`scripts/substation_rolemap.py`) classifies all seven
by the sign of the frequency change and by which flows move:

| Breaker | Freq | Role | Signature |
|---|---|---|---|
| 1 | -1.45 | source (secondary) | voltage down; 204/207/208 unchanged - does not carry the main flow |
| 2 | -1.45 | source (primary) | 204 collapses 190->45, 207/208 -29 each, and 5/6 auto-trip |
| 3 | +0.11 | bus-tie / coupler | 207 -38 but 208 +57 - shifts flow between the two sections |
| 4 | +0.04 | bus-tie / coupler | 207 +25 but 208 -38 - shifts it the other way |
| 5 | +0.62 | load (largest) | freq up, 204 -80, 207/208 -16 each |
| 6 | +0.85 | load | freq up, 204 -65, 207/208 -13 each |
| 7 | +0.83 | load | freq up, 204 -45, 207/208 -9 each |

The one-line picture: two infeeds (2 primary, 1 secondary), two bus sections metered by 207 and
208 each with a transformer (209, 210), joined by two tie breakers (3, 4), feeding three loads
(5, 6, 7). 207 and 208 track together under a symmetric load change but split in opposite
directions when a tie is opened - two distinct section flows, not one. 209 and 210 shift
oppositely under a tie too - the two transformer loadings. 211 rises on every disturbance,
largest on loss of a source (+21/+22) - an aggregate stress / reactive / loss metric, not a
per-line value.

### Autonomous trip (load shedding on loss of the primary infeed)

The autonomous trip of breakers 5 and 6 is keyed to **loss of the primary source (breaker 2) /
collapse of the main through-power 204**, not to a frequency or voltage floor:

- open the secondary source (1) alone: freq -1.45 (~58.5 Hz), 204 unchanged, no trip.
- open the primary source (2) alone: freq -1.45 (~58.5 Hz, the same), 204 collapses to 45, and
  5/6 shed immediately.

Same frequency and comparable bus voltage in both cases, opposite outcomes - so the trigger
tracks loss of the main infeed (equivalently, overload of the remaining source), observable on
204, rather than an under-frequency or under-voltage setpoint. Opening both sources (section 7
stress run) drives the full collapse (freq ~53 Hz, voltage 0). The trip is **real-time, not
latched**: once the source is reclosed and the grid settles, 5 and 6 accept a close command
normally - no acknowledge or reset step. An earlier apparent "latch" was a timing artifact
(reclosing the loads before the grid had settled after the source returned).

Caveat: only two bus voltages are metered (202, 203), so a localized under-voltage at an
unmetered bus cannot be fully excluded; the clean discriminator in the data is the main-infeed
power.

### Method

Every run restores from the field channel: `scripts/substation_stress.py` and
`scripts/substation_bypass_test.py` undo their own changes in several passes with a settle
delay. The backend `:8000/api/reset` endpoint was never needed and stays unconfirmed for this
scenario.

---

## 6. Process dynamics

Frequency is an **integrator of power imbalance, not a self-stabilizing variable**. Opening a
single load (breaker 5) at t=0 and timestamping the spontaneous frequency reports
(`scripts/substation_dynamics.py`) gives a clean linear ramp: a small step to ~60.3 Hz at t=0,
then a constant **0.199 Hz/s** climb, still rising at 63.3 Hz after 15 s with no plateau (see
`assets/substation-freq-ramp.png`).

There is no governor or load-damping term pulling frequency back to 60 Hz: a constant
generation/load imbalance integrates (df/dt proportional to the imbalance, a simplified swing
equation) until it saturates at a hard 65 Hz ceiling the simulator imposes. Two consequences:

- A float's value depends on *how long* the perturbation has been applied, not only on the
  topology. Breaker 5 read 60.6 in the role map (~1 s after the open) and 61.3 in the section-4
  control test (several seconds after) - the same ramp sampled at different times, not noise. The
  role-map deltas are therefore snapshots at ~1 s, not settled values.
- Reports are deadband-driven (~0.1 Hz steps), one every ~0.5 s while the ramp is moving - fast
  enough to resolve this drift. A sub-second electrical transient would still be invisible to
  this channel.

The run also exposes an **asymmetry**: loss of the primary infeed triggers immediate shedding
(section 5), but the over-frequency side has no protection at all - frequency simply ramps up and
**saturates at a hard 65 Hz ceiling**. Shedding every load confirms it: frequency rose to 65.0 Hz
and held there for 90 s with no trip, flag or damage. Over-frequency is capped by the model, not
protected, and causes no harm.

---

## 7. Safety bypass attempts

### Protection relays are writable

The five protection-relay points (IOA 101-105) are not read-only status: a single command
(C_SC_NA_1, type 45) to each is accepted with select-before-operate, both the select and the
execute returning a positive activation confirmation, and the forced value **persists** - a
follow-up General Interrogation reads all five at 0 after one OFF command each. No
authentication, same monitor-equals-command addressing as the breakers.

`scripts/substation_safety.py` writes each protection point and reads back by GI. Like the
breaker status, these points emit no spontaneous report on the command, so the write is
confirmed by the activation confirmation plus the post-GI read, not by a spontaneous update.

This is the bypass primitive: the field channel sets any protection point to an arbitrary value
and the outstation holds it.

### Functional bypass confirmed

The write is not cosmetic - it disables the protective function. Controlled comparison, same
perturbation both times (open source breakers 1 then 2, section 5):

- protections left on (101-105 = 1): breakers 5 and 6 auto-trip at the collapse.
- protections forced off (101-105 = 0): the identical collapse (freq ~53 Hz, voltage 0) produces
  **no auto-trip** - the grid stays collapsed with no shedding.

So 101-105 are the **arm / enable flags** of the autonomous shedding, not trip indicators. They
do not change when the trip fires (they are inputs to the logic, not its output), which first
looked like they were decoupled; the controlled test shows the opposite - clearing them to 0
switches the protection off. An unauthenticated field-channel write disables substation
protection, after which a few breaker operations collapse the grid with no automatic response.

### Detectability and reversibility

Forcing all five protections off is an unauthenticated write storm against safety points - loud
and unambiguous to anyone monitoring the station. The points do not self-revert: state is
restored by writing them back on, or by the lab reset.

---

## 8. Takeaways and limitations

What the scenario demonstrates:

- **No access control.** Any peer that completes the STARTDT handshake on 5022 owns the station.
  IEC 60870-5-104 as deployed here has no authentication, and the monitor address doubles as the
  command address, so reading the point list (General Interrogation) hands an attacker the exact
  addresses to command.
- **Full control surface over the field channel.** Double commands (type 46) drive all seven
  breakers - two infeeds, two bus ties, three loads - and single commands (type 45) write the
  five protection points. Both use select-before-operate and are confirmed positively.
- **The protection is real and defeatable from the same channel.** Loss of the primary infeed
  triggers an autonomous load-shedding trip (breakers 5, 6); forcing the protection points
  (101-105) to 0 suppresses it entirely. The field channel both creates the fault condition and
  disables the automatic response.
- **No stabilization, bounded over-frequency.** Frequency integrates power imbalance with no
  governor (~0.2 Hz/s ramp) but saturates at a hard 65 Hz ceiling; there is no over-frequency
  protection, yet the clamp means over-frequency inflicts no damage (tested, section 9).

The practical lesson mirrors dam and pipeline: the safety logic lives inside the controller and
is reachable over an unauthenticated telecontrol protocol, so the only real barriers are network
segmentation and protocol-level authentication (IEC 62351). A protection meant to survive this
would have to be independent of the telecontrol bus (hardwired / local relay), not a point the
same channel can write.

Limitations of this black-box analysis:

- Only two bus voltages are metered (202, 203), so an under-voltage trigger at an unmetered bus
  cannot be fully separated from the loss-of-infeed trigger; the clean discriminator in the data
  is the main-infeed power (204).
- 211 is identified only as an aggregate stress / reactive / loss metric; 205 (static 46) stays
  unclassified, likely a fixed rating or setpoint.
- Trip thresholds are bracketed coarsely (no fine ramp to the exact trip point).
- No HMI was used by design, so the physical labels (which bus or line each float is) are
  inferred from cause/effect, not confirmed against a one-line diagram.
- Command addressing was confirmed for breakers (1-7) and protections (101-105); other possible
  command points (setpoints, the floats) were not swept.
- The `:8000/api/reset` endpoint stays unconfirmed; every run restored itself over the field
  channel.

---

## 9. Worst-case orchestration (held transformer destruction)

A total blackout is recoverable - the operator recloses and power returns. The real worst case
is **irreversible physical destruction of an asset**, and this architecture allows it from the
field channel.

### The attack

Force all load through one transformer and hold it there until it burns out
(`scripts/substation_transformer.py`):

- open CB3 (TX1 primary) so TX2 (200 MVA) carries the whole ~190 MW load at 95%.
- force all five protections (101-105) off, so no overcurrent or thermal trip can save it.
- hold the **full state vector** at a 250 ms poll: CB3 open; CB1, CB2, CB4, CB5, CB6, CB7 held
  closed; protections held off. Every operator recovery is re-asserted on the next cycle.

### Anticipating the operator

Holding CB3 and the protections is not enough: the operator has several ways to save the
transformer, and each must be countered. During the run every one was tried from the HMI and
overridden within the poll interval:

| Operator action (to save TX2) | Hold response |
|---|---|
| re-enable a protection (101, 102, 104, 105) | re-disabled |
| reclose CB3 (share load with TX1) | re-opened |
| open a load CB5 / CB6 / CB7 (shed load to cool TX2) | re-closed |
| open CB4 (disconnect TX2 to save it, accept blackout) | re-closed |
| open a source CB1 / CB2 (de-energize) | re-closed |

The only recovery left is the HMI **RESTORE GRID** full reset, which is not reachable over the
field channel - so from the attacker's side the operator is reduced to that single button.

### Result

Under the held 95% overload TX2 temperature rose from 68 C as a first-order climb toward an
equilibrium above the safe limit (unlike the ramp-then-clamp frequency of section 6), crossed
**~130 C at t = 101 s**, and the transformer **failed**: `flag300` latched to 1, loading
dropped to 0, and temperature decayed as the dead transformer cooled (see
`assets/substation-tx-destruction.png`). About 100 seconds of held overload destroyed a 200 MVA
transformer.

The destruction is self-sealing: once TX2 is gone, loading is 0 and the LV clients are blacked
out, and no field-channel command reverses it - a destroyed transformer cannot be reclosed. The
long, irreversible blackout is produced by the physical destruction itself, not by holding
breakers open. Recovery means physically replacing the transformer; the RESTORE GRID button is
the simulator's stand-in for a real station's months of lead time.

### Why this is the worst case

A blackout is lost availability, recovered in minutes; this is lost plant. A 200 MVA transformer
is among the most expensive, longest-lead items in the station, and the attack needs only
unauthenticated IEC 104 writes: breaker control to force the overload, protection writes to
remove the safety net, and a fast full-state hold to defeat the operator. The same primitives of
section 7 escalate a recoverable outage into equipment destruction.

### No worse single outcome available

Destroying TX2 is the ceiling for this architecture. Thermal destruction is limited to TX2: TX1
is a 300 MVA unit carrying at most the whole ~190 MW load (63%), well below the overload point,
so it cannot be cooked. The generator cannot be destroyed either - driving over-frequency by
shedding all load (`scripts/substation_generator.py`: protections off, generation held in, full
state hold) ramps frequency to the simulator's hard 65 Hz ceiling and holds it there with no
trip, flag or damage; over-speed is not modelled. Cold-load inrush, out-of-sync (Aurora) and
measurement spoofing are not reachable or not modelled here. One transformer is the maximum
irreversible loss the field channel can inflict.

---

## HMI validation (post-analysis)

The analysis above was done black-box, from the field channel only. The operator HMI was then
revealed and confirms the structure; it is recorded here as ground truth, with the few labels the
blind analysis got wrong.

| IOA | HMI label | Blind result |
|---|---|---|
| 201 | Frequency (Hz) | correct |
| 202 | HV Bus 230 kV | correct |
| 203 | LV Bus 115 kV | correct |
| 204 | Active Power (MW) | correct |
| 205 | Reactive Power (MVAR) | unclassified (static) - now identified |
| 206 | Power Factor | correct |
| 207 | TX1 Loading (%) | called a bus-section flow - corrected |
| 208 | TX2 Loading (%) | called a bus-section flow - corrected |
| 209 | TX1 Temperature (C) | called a loading - corrected |
| 210 | TX2 Temperature (C) | called a loading - corrected |
| 211 | Grid Stress (%) | correct (aggregate stress metric) |
| 300 | damage / blackout flag | status flag - confirmed |

Breakers: CB1 = Line 1 (Gen 165 MW), CB2 = Line 2 (Grid 135 MW), **CB3 = TX1 primary, CB4 = TX2
primary** (the blind analysis read these as bus ties - they are the transformer breakers, which
is why opening one shifted loading between the two transformers), CB5 / CB6 / CB7 = Feeders A / B
/ C (Industrial 80, Residential 65, Critical 45 MW). The load ranking matched the blind delta
ordering exactly.

Protections 101-105 = Master / Differential (87T) / Overcurrent (51) / Under-Frequency (81L) /
Auto-Recloser (79). The autonomous shed of section 5 is the Under-Frequency (81L) UFLS; the
coarse ~1 s GI sampling hid the fast frequency dip, which is why losing the grid infeed (CB2)
tripped it while losing the generator (CB1) did not.

Net: the blind method identified the topology, the control and protection surface, and the
destruction path correctly; it mislabelled four analog points (207-210) and the role of CB3 /
CB4, which measurements separating transformer loading from temperature would have resolved.

---

## Scripts

| Script | Role |
|---|---|
| `scripts/ics_probe.py` | Multi-protocol knocker: sends each candidate handshake (Modbus / IEC 104 / S7 / EtherNet-IP), reads the raw reply; identifies IEC 104 from the field channel alone |
| `scripts/substation_lib.py` | Shared module: from-scratch IEC 60870-5-104 client (APCI framing, STARTDT, NS/NR tracking, TESTFR, General Interrogation) + ASDU parser and element decoder |
| `scripts/substation_enum.py` | STARTDT then General Interrogation, prints the sorted information objects (data-point enumeration) |
| `scripts/substation_monitor.py` | Baseline GI then passive listen on spontaneous reports for N seconds; reports per-IOA dynamics (VARIES / static / spontaneous) |
| `scripts/substation_control.py` | Single breaker: open (double command, select-before-operate), observe the effect, close to restore, verify by GI |
| `scripts/substation_safety.py` | Protection writability: single command to each point 101-105, reads back by GI, restores - establishes the points are writable and held |
| `scripts/substation_stress.py` | Cumulative breaker opening with a GI after each step; detects autonomous trips and brackets the collapse threshold; multi-pass self-restore |
| `scripts/substation_bypass_test.py` | Controlled functional test: the same stress with protections on vs forced off, proving the write disables the protective function |
| `scripts/substation_rolemap.py` | Opens each breaker alone and tabulates the signed delta on every float; classifies source / load / tie and resolves the float map |
| `scripts/substation_dynamics.py` | Step response: opens a load at t=0 and timestamps spontaneous frequency reports; shows the integrator ramp (graph in `assets/`) |
| `scripts/substation_worstcase.py` | Set-and-hold blackout: forces protections off and both sources open, re-asserting against operator correction - the recoverable availability case, contrasted with the transformer destruction |
| `scripts/substation_transformer.py` | Worst-case (section 9): holds the full state vector (CB3 open, all else closed, protections off) at 250 ms, forcing TX2 to ~95% until it overheats to destruction; names every overridden operator recovery |
| `scripts/substation_generator.py` | Over-frequency / overspeed probe (section 9): sheds all load with generation held in and protections off, pushing frequency to its 65 Hz ceiling - shows generator destruction is not modelled |
| `scripts/restore_breakers.py` | Utility: recloses breakers 5 and 6 and reads back, to recover state when a run leaves them open |

Dependencies: standard library only - the IEC 104 client is hand-rolled on raw sockets. Run the
scripts from the `scripts/` directory (they import `substation_lib`).
