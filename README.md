# SCC — SOC CarCharge

**BETA 0.0.8b2 · experimental · physical charger acceptance still pending.**

## Live use and saved settings

The **Bedienung** page displays real Home Assistant measurements in both observation and control mode. Observation may save SCC preferences, but cannot start, stop or command the charger. Charging requires explicit output mapping and exclusive-control confirmation in setup. The previous wallbox writer must be disabled first.

SCC stores the wallbox profile (11/22 kW), selected vehicle, MAN/AUTO, phases, current, house target and reserve in Home Assistant. The auto target SOC is stored **separately for each vehicle**. Preferences survive a browser reload and HA restart; a saved preference never resumes charging. A 22 kW profile cannot raise the installation, cable or measured charger limits. The isolated laboratory stores its own preferences in the browser and never restores a running simulation.

The laboratory is optional and hidden from the normal integration dashboard. To show it deliberately, use `show_laboratory: true` in the dashboard card. The public online simulator remains independent.

## Map the readings in setup

Use the native HA **Configure** dialog to assign existing entity readings; no installation-specific entity names are built into SCC.

| Source | Setup choice and meaning |
| --- | --- |
| PV | Select one or several independent generation power sources. W/kW are converted and summed. Select a total **or** its component sources; never both. Mixed AC/DC groups need an upstream normalized source. |
| Grid | Choose one signed whole-home meter, or separate import/export power sources. Set explicitly whether positive values mean import or export. Separate import/export is normalized before the net value is calculated. |
| House load | Optional display source, with explicit sign and an option saying whether the reading includes the EV charger. This value is not subtracted again from the charging surplus. |
| House battery | Map power and SOC; choose whether positive power means charging or discharging. DC/AC conversion is configured explicitly. |
| Wallbox | Use an existing coherent go-e API-v2 snapshot, or map generic HA feedback: power, plugged in, permission, error, current, phases, voltage and limits. Output mappings are separate from feedback. |
| Each car | Assign its own SOC reading and optionally a plugged-in/identity reading with the exact documented connected state. Configure both cars as separate vehicle profiles. |

SCC calculates surplus itself from whole-home grid export, actual charger power and battery discharge. All PV inputs must be available and sufficiently aligned; a missing source is not silently omitted. Values that stay unchanged do not by themselves prove an outage. Check the original measurement time, especially for cloud vehicle data. A generic vehicle plugged-in signal may refer to another charging location; explicitly choose the car when its association with this wallbox is uncertain. Vehicle selection is locked during an owned charging session.

[Online simulator](https://docter77.github.io/ha-soc-carcharge/) · [Beta download](https://github.com/Docter77/ha-soc-carcharge/releases/tag/v0.0.8b2) · [Deutsche Installation](docs/INSTALL_DE.md) · [Report an issue](https://github.com/Docter77/ha-soc-carcharge/issues)

Try the browser-only laboratory without installing HA: adjust PV power, house consumption, house-battery SOC and vehicle SOC under **Umgebung und Störungen**, then advance virtual time. The house-battery SOC is a test input in this laboratory; it is not a physical storage forecast. No connection to a charger or HA is possible from the public simulator.

SCC charges an electric vehicle around a **house-battery target SOC**. Separate PV On/PV Off curves and an offset prioritize storage below target. Fast filtering adjusts current; Slow filtering stabilizes start, HOLD and stop decisions. Basic surplus operation and manual charging are also available.

Observation is the default. Optional active control uses existing Home Assistant entities for charger permission, current and phases. Installation does not start charging. Before explicitly enabling control, disable the previous controller for that wallbox. No direct vendor credentials or private installation scripts are required.

## Features

- Manufacturer-independent PV/grid/battery sources, units and signs through setup.
- External or fixed house-battery target, paired curves, offset and SOC current stages; equivalent amp adaptation for one and three phases.
- Reserve/full-battery hysteresis, current/phase/cable/hardware limits and a shared power budget.
- Fast/Slow time-based filters. Missing power data retains the last valid regulation state; a hint after 120 seconds, no added power-data outage stop or increase based on missing data.
- Read-only go-e API-v2 snapshots or generic HA charger feedback entities.
- Opt-in outputs: permission switch/select, current number and phase select. New feedback must confirm commands; a successful service call alone is not confirmation.
- Generic vehicle profiles with optional SOC and optional wallbox-specific identification. MAN uses the selected vehicle's SOC target; without SOC, phase/current/start/stop. The SOC source is locked for the session.
- Graphical Bedienung: MAN/AUTO, phases, current, auto target, house target/reserve and PVFlow-style actual measurements. An active instance controls only its own SCC entities. An observer shows genuine telemetry with saved preferences and no wallbox commands. Unavailable telemetry shows placeholders and never simulated values.
- Separate browser-only laboratory. Automatic phase changes at least six minutes apart; manual changes bypass only the time lock, never stop/current-free/confirmation requirements.

## Installation and status

[Installation](docs/INSTALL.md) · [Measurements](docs/INPUTS.md) · [Behavior](docs/BEHAVIOR.md) · [Setup](docs/SETUP_TARGET.md) · [Release readiness](docs/RELEASE.md)

HACS layout, bundled dashboard, generic setup and native controls are prepared. Disposable HA tests cover the complete native service route. The dashboard and control service route are tested with synthetic HA state. A supervised go-e session has also reached three-phase charging; wider hardware acceptance remains incomplete. A separate-hardware commissioning cycle and an independent HACS download/update test remain required. Add this repository as a HACS custom integration and enable beta/pre-release versions; no default-catalog inclusion is claimed. Isolated tests do not establish physical acceptance.

## Limits

This is an experimental candidate. Electrical installation limits and correct measurement topology must be supplied by the installer. SCC checks duplicate outputs among SCC instances; it does not automatically disable or reliably detect every external competing controller. No thermal model, universal forecast/day/night target generator or hardware certification is provided. Use a valid external target source or a fixed target. Battery discharge allocation zero means no additional battery allocation.

Active settings and commands are persisted. An interrupted owned session is recovered toward confirmed stop, never an automatic restart. Stop and wait for confirmation before unloading or changing setup. Dashboard resource/card registration is currently manual; assets are bundled and require no separate download.

## Development

Python 3.12+ and Node.js 22+ for offline tests; a compatible Home Assistant runtime for native tests.

```console
python -m unittest discover -s tests -v
node --test tests/*.mjs
python tools/day_scenarios.py --output /tmp/scc-days --seeds 3
python tools/build_release.py --output /tmp/scc-artifacts
```

Without HA, native tests are explicitly skipped. Run those in a disposable HA environment, never a production configuration. Builds exclude real diagnostics, replay exports, caches and credentials. CI tests/builds; it never deploys to HA or publishes automatically.

MIT licensed. Published as a GitHub pre-release for supervised beta testing.

## MAN storage use and solar mode switching

Two saved checkboxes control **Use house battery in MAN** and **Sunrise AUTO / sunset MAN**. The MAN battery SOC limit is a separate saved percentage. With a configured writable battery discharge-current entity, SCC requests the reduced limit (default 0.5 A) when battery use is disabled or its SOC reaches the threshold. This is a current cap, not a promise of zero battery energy: 0.5 A at battery voltage can still supply power. The installation's hard battery reserve remains a separate bound.

SCC journals the previous limit before writing, waits for new feedback, and restores its own change when the session ends or the mode changes. It does not overwrite a limit changed independently by another writer. No battery output is guessed; without a mapped, validated A-valued number entity, this inverter control is unavailable and the existing reserve still applies.

The optional sun switch uses Home Assistant's local sunrise/sunset events. Sunrise selects AUTO and sunset selects MAN. It changes the selected mode and never arms or resumes an idle charging session. No private IP, car identifier or credentials are required by the public package.

Home Assistant restarts require prior explicit user approval. The previous-controller switch can be mapped as an interlock: SCC refuses a new start while it is on or unavailable. Stop SCC before handing the wallbox back to another controller.

## Startup and unavailable storage readings

Startup waits for mapped wallbox and storage outputs using Home Assistant retries. A failed initialization never replaces saved preferences with defaults. The live dashboard always uses genuine telemetry, including while the integration is starting. Simulation stays in the separate laboratory.

A temporarily unavailable storage-current output never stops an existing charge. If no cap is needed, charging continues normally. If a cap or its acknowledgement is needed, SCC waits with the last confirmed wallbox state: no new start, phase change or current increase. The data gap has no forced-stop timeout. When readings return, SCC continues the same explicitly started session. The user's Stop and independent policy/safety stop conditions remain effective. Missing readback is never treated as a successful cap.

For distinct signed grid sources, list them in `grid_entities`; never add a total to its components. A previous-controller interlock must cover its manual and automatic writers, including already running scripts.

The display retains the last genuine PV/grid/house/battery measurements through unavailable readings and labels the data gap. This cache is scoped to the selected SCC entry and never feeds the control policy. Charger feedback remains unmodified.

## Continuous calculations, controls and AUTO vehicle selection

Fast/Slow surplus and SOC curves are calculated from genuine readings in MAN, while stopped and while an external controller has charging permission. This display calculation has no actuator capability. During an owned AUTO session, displayed control filter values follow the actual policy memory. Missing data retains the last valid display with a visible held flag.

Normal current preference changes use the configured stabilization delay (30 seconds in the reference installation), for both increases and decreases. Physical hardware and cable reductions remain immediate. Each vehicle keeps its own target SOC. In vehicle AUTO selection, the displayed target and edits belong to the actually detected vehicle, not to an unrelated default.

Stop is always clickable in the active dashboard and attempts the mapped permission-off output even for external charging, missing telemetry or a failed journal save. It does not arm a session. A running external charge is not silently adopted: stop it explicitly and then start SCC. Missing storage readings or a slow storage-write acknowledgement never introduce a forced charge stop.

For shared vehicles, an automatically qualifying plugged-in signal must include this wallbox's site/zone. A car charging at another home is excluded. See [site-qualified vehicle readings](docs/VEHICLE_IDENTITY.md). The compact sidebar shows MAN battery use/SOC-floor controls in MAN and AUTO house-target/reserve controls in AUTO. The default public Mercedes drawing and its source are documented in [artwork](docs/ARTWORK.md); household photographs and license plates are excluded.


Explicit running-session takeover: the Start control becomes Take over for a confirmed, fresh, already charging wallbox. This emits no start/stop output. A site may opt in with card option `auto_takeover_after_s: 3`: new slider interaction then adopts the ongoing session after 3 quiet seconds, rechecking feedback, connection, permission and measured charging power. Stop, leaving the card, entry changes or invalid feedback cancel this intent. Saved settings and HA startup never schedule takeover. Current changes retain the configured current deadline from the last current preference change.

The saved native number **Strom Wartezeit** sets the current-change quiet period (0–300 seconds), initialized from setup. For three-second slider control, set this number to 3 and the card option `auto_takeover_after_s: 3`. Both can be configured independently. Changing this preference while charging does not unload the controller or restart HA. A fresh, healthy wallbox report still has to acknowledge the actual current.
