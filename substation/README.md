# Copperline Scenario — Electrical Substation (SCADA/ICS)

Black-box analysis of CyberCity's "Copperline" scenario: an electrical substation.

> Local, isolated test environment, for educational purposes. See the [usage scope](../README.md#scope-and-usage).

---

## 1. Context and perimeter

<!-- Fill in once recon is done. Confirm every value against a real query, assume nothing. -->

- **Target service:** `TBD`
- **Supervision (HMI):** http://localhost:3000 (confirm the Copperline view)
- **State reset:** backend `:8000/api/reset` or HMI restore button (to confirm)

---

## 2. Reconnaissance

<!-- Record the real commands run and their real output. Two sub-steps, as in dam/ and pipeline/. -->

### Service identification

### Data-point enumeration

---

## 3. Data-point mapping

<!-- Classify by observation (measurement vs command) and cross-validate against the HMI. -->

---

## 4. Manipulation vectors

<!-- Each characterized action: cause -> observed effect, the exact write performed, and whether it holds or reverts. -->

---

## 5. Safety mechanisms (thresholds, protections)

<!-- Measured thresholds, protection behaviour (latched vs real-time), and the method (reset between runs). -->

---

## 6. Process dynamics

<!-- Latencies, time constants, any model fitted to the measurements. Graphs go in assets/ and are referenced here. -->

---

## 7. Safety bypass attempts

<!-- Direct writes to protection points: accepted at protocol level? reverted? recomputed vs plain memory? What a realistic bypass requires. -->

---

## 8. Takeaways and limitations

<!-- What the scenario demonstrates about the protocol, and which protections / variables are reachable from the field channel. -->

---

## 9. Worst-case orchestration

<!-- Chained sabotage held by a set-and-hold supervisor, mirroring dam section 10 / pipeline section 9. -->

---

## Scripts

Scripts are added here as the analysis produces reusable tooling, mirroring `dam/scripts/` and
`pipeline/scripts/` (a shared client + reset library, then one script per characterized
behaviour).
