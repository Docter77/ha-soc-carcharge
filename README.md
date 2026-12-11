# SCC — SOC CarCharge

**BETA 0.0.8b1 · experimental · physical charger acceptance still pending.**

[Online simulator](https://docter77.github.io/ha-soc-carcharge/) · [Beta download](https://github.com/Docter77/ha-soc-carcharge/releases/tag/v0.0.8b1) · [Deutsche Installation](docs/INSTALL_DE.md) · [Report an issue](https://github.com/Docter77/ha-soc-carcharge/issues)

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
- Graphical Bedienung: MAN/AUTO, phases, current, auto target, house target/reserve and PVFlow-style actual measurements. An active instance controls only its own SCC entities. An observer instead shows a labeled simulation.
- Separate browser-only laboratory. Automatic phase changes at least six minutes apart; manual changes bypass only the time lock, never stop/current-free/confirmation requirements.

## Installation and status

[Installation](docs/INSTALL.md) · [Measurements](docs/INPUTS.md) · [Behavior](docs/BEHAVIOR.md) · [Setup](docs/SETUP_TARGET.md) · [Release readiness](docs/RELEASE.md)

HACS layout, bundled dashboard, generic setup and native controls are prepared. Disposable HA tests cover the complete native service route. The polished dashboard has been tested with synthetic HA state; no production charger or vehicle was commanded. A separate-hardware commissioning cycle and an independent HACS download/update test remain required. Add this repository as a HACS custom integration and enable beta/pre-release versions; no default-catalog inclusion is claimed. Isolated tests do not establish physical acceptance.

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
