# Behavior: 0.0.8 test candidate

## Development update, 11 December

SCC now uses the same SOC-dependent amp adjustment for one and three phases: below the first stage current is reduced; above it the allowance rises progressively from zero to one and then four amperes. At the existing Max2 stage the configured phase-specific maximum is requested. The user limit and shared inverter/PV/battery/house-load budget still cap the result. No new SOC-max-minus-five threshold was introduced. Current stabilization and the 360-second automatic phase-switch interval remain unchanged.

Example: PV 8.5 kW, inverter 10 kW, house 0.8 kW, margin 0.2 kW, sufficient battery allocation and 92% house SOC yield a maximum physical budget of 9 kW: at three times 230 V, 13 A / 8.97 kW. A higher SOC allowance cannot turn that into 16 A / 11.04 kW.

The local opt-in control adapter is under isolated testing. Its native vehicle setup accepts arbitrary names, optional SOC sources and optional wallbox-specific identity signals. Each started session binds one vehicle's SOC source; ambiguous identity blocks a start. A vehicle without SOC uses direct phase/current/start/stop control. The graphical Bedienung page binds native SCC controls for enabled instances. The laboratory remains an isolated simulator. These development additions have not been deployed or hardware-accepted.

| Condition | Model behavior |
| --- | --- |
| SOC below target | Curves prioritize battery; offset shifts both |
| Slow ≥ PV On | Start proposal after confirmation; current follows Fast and limits |
| PV Off ≤ Slow < PV On | HOLD: running model drops to minimum; stopped model stays off |
| Slow < PV Off | Stop proposal after cloud tolerance |
| Battery full | Hysteresis-based override; minimum charging can involve grid import |
| Confirmed reserve/hardware limit | Corresponding protection takes priority |
| Power/target missing | Hold last model budget/state indefinitely; hint after 120 s; no new start/increase from stale data |
| Charger feedback invalid | No actionable proposal; exact reason shown |

Observation mode proposes decisions only. An explicitly enabled controller executes its configured outputs, with acknowledgement and ownership checks. Laboratory decisions remain virtual.

Fast defaults to 20 s and Slow to 90 s: filter time constants, not polling intervals. In curve mode SOC current, reserve and full-battery rules remain coupled. Thresholds, physical limits and source conventions are configurable. Established PCHIP curves are used; the observer does not invent a forecast.

MAN in the lab uses a vehicle-SOC target when available, otherwise phase/current/on/off. Automatic virtual 1P↔3P switching requires a sustained suitable budget/SOC, then stop/current-free/phase confirmation. Automatic switches are at least 360 s apart. Manual switches bypass only the time lock. The initial MAN-kWh model remains for legacy replay compatibility, not the current user-facing goal.
