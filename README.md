# SCC — SOC CarCharge

**BETA 0.0.8b16 · experimental · physical charger acceptance still pending.**

[Set up the optional go-e unplug lock](#optional-go-e-unplug-lock) · [Deutsche Anleitung](docs/INSTALL_DE.md#optionale-go-e-sperre-nach-dem-abstecken)

## Live use and saved settings

The **Bedienung** page displays real Home Assistant measurements in both observation and control mode. Observation may save SCC preferences, but cannot start, stop or command the charger. Charging requires explicit output mapping and exclusive-control confirmation in setup. The previous wallbox writer must be disabled first.

SCC stores the wallbox profile (11/22 kW), selected vehicle, MAN/AUTO, phases, current, house target and reserve in Home Assistant. The auto target SOC is stored **separately for each vehicle**. Preferences survive a browser reload and HA restart; a saved preference never starts a stopped charger. A 22 kW profile cannot raise the installation, cable or measured charger limits. The isolated laboratory stores its own preferences in the browser and never restores a running simulation.

The laboratory is optional and hidden from the normal integration dashboard. To show it deliberately, use `show_laboratory: true` in the dashboard card. The public online simulator remains independent.

### Current selector minimum

The slider starts at the SCC minimum current (`min_current_a`, default 6 A). For a go-e charger, check the device's minimum charging current (`mca`) and the lower bound reported by the mapped current control (`amp`). Both must allow the desired value. The current setpoint and maximum limit (`ama`) are separate settings.

To make 6 A selectable on a compatible charger, wait for the SCC session to end, then set the SCC minimum to 6 A in the integration options. Check that the dashboard slider starts at 6 A. This setting also defines the minimum used for preconditioning and AUTO minimum-current operation.

### Dashboard v30

The public demo renders the same control component as this dashboard with synthetic inputs. When updating the dashboard, change the import in frontend/scc-demo.mjs and its simulated control bindings together. The demo-sync test checks the actual card import, bundled bytes, version, controls and behavior. The virtual power plant does not connect to Home Assistant.

In manual mode the PV status reads **MAN**. In AUTO it shows the PV command (ON, HOLD or OFF). Missing measurements remain visible in Diagnostics and Fast/Slow continue to update in either mode.

Use the module `/carcharge_observer_static/carcharge-debug-card-v34.js`. Replace the previous dashboard resource and reload the page. Optionally add `pv_display_entity: sensor.pv_total` to the card to show the same PV total as another dashboard. Use your own total in W or kW with the configured PV conversion. This value replaces the displayed sum only. A missing inverter remains marked in diagnostics. An upstream template may report zero when a source is missing.

The dashboard uses SCC Fast/Slow whenever available. For older backends that omit both when PV is incomplete, it filters the live grid, charger and storage readings independently, including while idle. The first sample seeds both filters. A negative value represents a deficit. Browser calculations have no effect on charging.

### Inverters that switch off at night

Select only those generators under **PV sources that shut down at night** in the integration options. The list is empty by default. When Home Assistant reports `sun.sun` below the horizon, SCC counts an explicitly selected `unavailable` generator as 0 W in the PV budget and dashboard. Diagnostics labels it as night shutdown. Daytime outages, unknown states, a missing sun signal or an offline grid or battery meter never use this exception. Real readings always take priority.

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

SCC calculates surplus itself from whole-home grid export, actual charger power and battery discharge. The physical PV budget requires complete, aligned PV inputs. Fast and Slow use grid, EV and battery readings independently. Values that stay unchanged do not by themselves prove an outage. Check the original measurement time, especially for cloud vehicle data. A generic vehicle plugged-in signal may refer to another charging location; explicitly choose the car when its association with this wallbox is uncertain. Vehicle selection is locked during an owned charging session.

[Online simulator](https://docter77.github.io/ha-soc-carcharge/) · [Beta download](https://github.com/Docter77/ha-soc-carcharge/releases) · [Deutsche Installation](docs/INSTALL_DE.md) · [Report an issue](https://github.com/Docter77/ha-soc-carcharge/issues)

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

Active settings and commands are persisted. A previously owned session is reconciled to fresh actual wallbox state without a restart-induced output. A stopped wallbox is never started from saved intent. Stop and wait for confirmation before unloading or changing setup. Dashboard resource/card registration is currently manual; assets are bundled and require no separate download.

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

**Who enforces the inverter minimum SOC?** The PV inverter and battery management system enforce the battery’s own discharge minimum. In MAN, treat that minimum reading as informational. Reaching it, falling below it or temporarily losing that reading alone should not stop grid charging. Leave the inverter’s protection enabled. The optional MAN discharge cap, the configured SCC reserve and the vehicle charge target are separate controls.

Changing the discharge limit during MAN does not stop charging. An independent change after a confirmed cap cancels the old restore value. If grid-only charging or the reserve still requires a temporary cap, SCC journals the latest limit before reducing it again. It never raises a stricter limit to apply the cap. On release SCC restores only its own confirmed change. Without a mapped, validated A-valued number entity, this inverter control is unavailable and the existing reserve still applies.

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

Stop is always clickable in the active dashboard and attempts the mapped permission-off output even for external charging, missing telemetry or a failed journal save. It does not arm a session. Use Take over for a confirmed external charge, or opt into automatic takeover for an identified vehicle at this site. Missing storage readings or a slow storage-write acknowledgement never introduce a forced charge stop.

For shared vehicles, an automatically qualifying plugged-in signal must include this wallbox's site/zone. A car charging at another home is excluded. See [site-qualified vehicle readings](docs/VEHICLE_IDENTITY.md). The compact sidebar shows MAN battery use/SOC-floor controls in MAN and AUTO house-target/reserve controls in AUTO. The default public Mercedes drawing and its source are documented in [artwork](docs/ARTWORK.md); household photographs and license plates are excluded.


Explicit running-session takeover: the Start control becomes Take over for a confirmed, fresh, already charging wallbox. This emits no start/stop output. A site may opt in with card option `auto_takeover_after_s: 3`: new slider interaction then adopts the ongoing session after 3 quiet seconds, rechecking feedback, connection, permission and measured charging power. Stop, leaving the card, entry changes or invalid feedback cancel this intent. Saved settings never schedule a new Start. A previously owned running session is reconciled on startup; explicit per-profile automatic takeover may adopt a freshly confirmed already-running charge. Current changes retain the configured current deadline from the last current preference change.

The saved native number **Strom Wartezeit** sets the current-change quiet period (0–300 seconds), initialized from setup. For three-second slider control, set this number to 3 and the card option `auto_takeover_after_s: 3`. Both can be configured independently. Changing this preference while charging does not unload the controller or restart HA. A fresh, healthy wallbox report still has to acknowledge the actual current.


## Running-session continuity and preconditioning

An HA restart is not a Stop request. A previously owned running session is reconciled against fresh measured permission, EV power, current, phases and site-qualified vehicle identity. Confirmed current/phases become the startup baseline; unacknowledged old slider/phase commands are not replayed. Missing feedback waits without output changes. A physically stopped or waiting wallbox is never started from saved intent. An explicitly pending Stop remains effective.

Each vehicle profile may opt into `auto_takeover` for an already-running charge. It requires a fresh, unique wallbox/site-specific plug identity, fresh actual EV power above 50 W and the previous-controller interlock. It does not start an idle charger.

The **PreCond aus dem Netz erlauben** switch defaults to off. Switching it off ends the override. Enabling it requires a new climate cycle. This grants permission for grid import without forcing grid-only power. An optional per-vehicle `preheat_entity` / `preheat_value` authorizes preconditioning supply. A newly active, site-qualified signal may start the configured wallbox at its native minimum current, using the same SCC actuator and acknowledgement path. The grid switch alone sends no heating command to the car. Current phases are retained. The normal user preferences and car target remain saved; the target may be exceeded only while this explicit preconditioning override is active. When preconditioning ends, a session created only for preheat stops; an existing session returns to its normal policy. The existing 30-minute bound prevents a stuck climate signal from holding the override indefinitely. Loading an ON at startup does not start an idle charger. Stop blocks preheat until a confirmed OFF/new cycle.

Sunrise/sunset do not alter an ongoing MAN session. The automatic mode is deferred until that session ends; an explicit mode choice cancels the deferred change.

Display Fast/Slow depend on measured grid, EV power and battery power, not on the availability of individual PV sources or actuator ownership. PV readings remain required where physical charging policy needs them. A display-only browser cache retains genuine power values and curve/filtered values across refresh; retained values are visibly labelled and never enter charging policy or replace wallbox feedback.


MAN with a configured storage discharge limit uses the battery floor to restrict discharge instead of blocking grid charging. New starts and increases wait for the requested cap to be confirmed. AUTO keeps the reserve and MAN retains the vehicle target. A small nonzero cap can still supply some battery power.

### Start vehicle climate
**PreCond → Sofort** sends one request to the confirmed local vehicle. Require a site-qualified plug sensor and fresh off/on climate status. For MBAPI2020 SCC matches the native immediate start button by device, vehicle identifier and integration entry. For other providers select the climate start button of the same device in the profile. The separate grid switch permits minimum charging on a new climate cycle. With grid support disabled the car may consume its own battery. Stopping charging does not stop the vehicle climate. Observation has no vehicle commands.

**Stop** ends active preconditioning on the confirmed local Mercedes. The button next to **Sofort** becomes available when the car reports active climate and its native stop button is available. SCC checks the vehicle and plug again on press. The command leaves the departure plan in place. Once the car reports climate off, temporary charging support ends and an independent charging session follows its own policy. The main **STOP** controls charging separately.

### PreCond by departure time

Use **PreCond → Abfahrt** on card v34. Choose a weekday, date, departure time and lead time, then press **Planen**. The default is 10 minutes per vehicle, adjustable from 5 to 30 minutes. For a 00:05 departure with a 10-minute lead, Home Assistant requests **Sofort** at 23:55 the previous evening. It requests a climate stop at 00:05 only for the same confirmed cycle. **Ändern** replaces the appointment. **Löschen** cancels a pending local appointment. Use **Stop** to end active climate.

**In HA geplant** shows the local start and departure. **Klimastart angefordert** means that HA is waiting for the car. **Klima läuft** requires vehicle feedback. A rejected or unconfirmed command is never repeated. If feedback is missing, check the Mercedes app. The main **STOP** controls the charger. Grid support remains opt-in and follows the actual climate signal.

HA must be running at both times. Close the browser if desired. The car must be plugged in, uniquely identified at this site and reachable. SCC requires the same MBAPI2020 device and account for climate status, both native buttons, departure mode and departure time. Active or ambiguous manufacturer schedules block scheduling and automatic start. SCC leaves vehicle schedules untouched. It skips a pre-existing climate cycle and refrains from an automatic stop if the vehicle or cycle can no longer be verified.

Choose today through the same weekday next week in the HA time zone. Leave the full lead time before departure. Clock-change gaps and ambiguous local departure times are rejected. The SCC time entity schedules the next occurrence. The datetime entity accepts a date. The number entity stores the lead for the next save. A saved appointment keeps its original lead until explicitly changed. A restart preserves future appointments and skips missed starts. Recreate any pending appointments from older versions after checking the car. No previous manufacturer requests are imported.

## Optional go-e unplug lock

A go-e can return to neutral after unplugging. Its default policy may then allow charging on the next connection before SCC takes over. The [Home Assistant automation blueprint](https://github.com/Docter77/ha-soc-carcharge/blob/main/blueprints/automation/scc/goe_unplug_lock.yaml) restores the manual stop on an empty connector. Installing or updating SCC alone leaves this automation disabled until you create it.

1. Use SCC 0.0.8b14 or later with exclusive control, go-e snapshot feedback and the manual mode selector configured for **2 = allow** and **1 = stop**. Confirm that **0 = neutral** on your charger. Keep any existing equivalent lock as the sole guard or disable it before enabling this one.
2. In Home Assistant, import the linked blueprint under Settings → Automations & scenes → Blueprints. Create one automation per charger. Select the SCC decision reason sensor, its timestamped go-e snapshot, the vehicle-connected binary sensor and the same manual mode selector as in SCC. The binary sensor must report off for an empty connector. Select any additional handover switches that enable another controller. Each must be off.
3. After unplugging, check for manual stop (frc 1), no permission (alw false) and 0 W before reconnecting. This is a software check. Very fast reconnection, offline HA or stale readings may leave the default charging policy in effect.

The blueprint checks the configured output, controller ownership, external controller, preconditioning, cable and a snapshot no older than 15 seconds (car 1, err 0 and nrg[11] 0 W). It rechecks after one second before sending only the stop option. It waits up to one minute for selector feedback before another attempt. The lock works independently of MAN/AUTO and never starts a session or changes current or phases. A local installation confirmed the unplug and reconnect sequence in MAN. AUTO has simulated coverage only.

### House battery target and PV thresholds

In curve mode with an external target, choose **Auto** to follow the configured source or **Fix** to use the stored setpoint. Existing installations retain Auto. The fixed value can be saved in advance. It must exceed the reserve by at least five percentage points. The active source and setpoint survive reloads. Changing the source does not start a stopped session. Both modes use the same SOC curves and offset. A missing automatic target never silently selects Fix.

**Fast** drives current adjustment. **Slow** is compared with **PV On** and **PV Off** for start, hold and stop decisions. All four values are in watts. The public demo uses a synthetic automatic target of 60%.

## Optional three-phase MAN starts

For a three-phase installation in control mode, enable **MAN immer 3 Phasen** in the integration’s switch entities while stopped. The default is off. Normal manual starts then use three phases. The saved AUTO choice is retained. An existing charge resumed after a restart and preconditioning retain the actual phases. The switch does not issue a Start. The public simulator has a separate synthetic checkbox for this option.

During a phase change, SCC can wait up to 30 seconds for the same vehicle identification to return while connected and inhibited. A conflicting identity is not a missing reading. A real unplug does not authorize a new start.
