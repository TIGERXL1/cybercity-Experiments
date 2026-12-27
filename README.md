# CyberCity — ICS/OT Write-ups

Personal exploration notes and write-ups on the [ine-labs/cybercity](https://github.com/ine-labs/cybercity) lab, an industrial control systems (ICS/OT) security training platform that simulates several critical-infrastructure installations.

Goal: document, scenario by scenario, a **black-box** analysis approach — reconnaissance, mapping of data points, characterization of process behavior, and study of the conditions that trigger the safety mechanisms.

## Scope and usage

All manipulations are performed on a **local** instance of the lab, in an isolated test environment, for learning purposes. No real system is targeted. CyberCity is distributed under the MIT license by INE. Only reproduce these techniques on systems you fully own or for which you have explicit written authorization.

## Environment

- Attack host: Parrot OS / Exegol
- Lab: CyberCity in a local Docker container
- Tools: `nmap`, `mbpoll`, `pymodbus`, Wireshark

Starting the lab:

```bash
git clone https://github.com/ine-labs/cybercity.git
cd cybercity
docker compose up --build
```

Supervision dashboard (HMI): http://localhost:3000
Backend API (reset, state): http://localhost:8000

Resetting the simulated state:

```bash
curl -X POST http://localhost:8000/api/reset
```

## Scenario index

| Scenario | Theme | Protocol | Status |
|---|---|---|---|
| [Dam (HydraGuard)](dam/README.md) | Dam + water treatment | Modbus/TCP (5020) | Complete (Modbus access) |
| [Redwater (Compressor Station)](pipeline/README.md) | Natural-gas pipeline compressor | Modbus/TCP (5023) | Complete (Modbus access) |
| [Copperline (Substation)](substation/README.md) | Electrical substation | IEC 60870-5-104 (5022) | Complete (black-box, field channel) |

## Common method

1. Scenario context and perimeter
2. Reconnaissance and service identification
3. Mapping of data points (registers, coils, etc.)
4. Characterization of process behavior through observation/action
5. Study of safety mechanisms (thresholds, alarms, dynamics)
6. Takeaways and limitations

Guiding principle: **assume nothing from the lab documentation**. Mappings and thresholds are derived empirically, then cross-checked afterwards against official information when it is available.
