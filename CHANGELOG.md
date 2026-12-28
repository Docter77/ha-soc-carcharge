# 0.0.8b16 — Separate MAN phase policy

- Optional MAN three-phase starts, off by default. Keep the saved AUTO phase and preserve actual phases during takeover and preconditioning.
- Wait briefly for the same vehicle during an inhibited phase change. Preserve stop and conflict handling.
- Use card v34 with live UI v21. The public simulation has no device access. Physical acceptance is still pending.

# 0.0.8b15 — House battery target selection

- Select Auto or Fix for a configured external target. Keep the saved fixed value separate from the current calculated target.
- Show PV On and PV Off beside Fast and Slow in watts.
- Use `/carcharge_observer_static/carcharge-debug-card-v33.js` after updating the integration and restarting Home Assistant.

# 0.0.8b14 — Optional go-e unplug lock and PreCond Stop

- Import the [go-e blueprint](https://github.com/Docter77/ha-soc-carcharge/blob/v0.0.8b14/blueprints/automation/scc/goe_unplug_lock.yaml) to restore manual stop after unplugging. Enable only one guard per charger. Existing installations with a local guard can keep it.
- Select the matching go-e snapshot, cable and manual mode selector. The blueprint requires exclusive SCC control. It never starts charging.
- Set the dashboard resource to `/carcharge_observer_static/carcharge-debug-card-v32.js` and refresh the browser. The small **Stop** beside **Sofort** stops vehicle climate. The main **STOP** controls charging.

A local version of the guard passed a physical unplug and reconnect in MAN. The public blueprint and AUTO behavior were tested in isolated HA with simulated signals. A scheduled climate stop was also confirmed on a vehicle.

# 0.0.8b13 — Local HA preconditioning timer

Choose a single departure with weekday, date and lead time. Home Assistant uses the native immediate climate buttons. The default is 10 minutes, adjustable from 5 to 30 per vehicle. The card shows the planned start and departure. Automatic stop requires confirmation of the same cycle.

Update the existing resource to `/carcharge_observer_static/carcharge-debug-card-v31.js`. Check the vehicle app before recreating old appointments. Existing vehicle schedules stay untouched. HA must be online and the same plugged-in vehicle must be identifiable at the site. No missed starts or legacy commands are replayed.

Beta tested with simulated commands only.

# 0.0.8b12 — Weekday and date for one-off departures

- Card v30 shows a weekday and calendar date for a single departure. Past clock times default to tomorrow. HA queues later dates until the requested clock time is unambiguous. Mercedes chooses when to start preconditioning.
- Show reservation, submission and vehicle confirmation separately. Surface blocked planning conditions. Keep the existing time-only entity, immediate climate controls and weekly profiles independent.

# 0.0.8b11 — Stop active preconditioning

- Card v29 adds **Klima stoppen** beside **Sofort** for a confirmed local Mercedes. The dedicated native climate stop action keeps departure plans intact. The main charging stop stays independent.
- Added matching simulator controls and tests for vehicle changes, stale controls and duplicate presses.

# 0.0.8b10 — Mercedes departure scheduling fix

- Preserve the original entity registry keys and pass the uppercase VIN to MBAPI2020 for creating, changing and cancelling a single departure. Keep device and account checks in place. No dashboard update is required for users of card v28.

# 0.0.8b9 — PreCond now or by departure

- Schedule, replace and cancel a single departure for a confirmed local Mercedes through MBAPI2020. Keep immediate start, charging and grid support independent. Show vehicle feedback and protect weekly plans.
- The demo uses the same controls with simulated per-car plans.

# 0.0.8b5 — PV night shutdown

## 0.0.8b8

- Show a wallbox and NoCar for a confirmed empty connector in the live dashboard and demo. An unknown connection stays distinct. Saved vehicle profiles and charge control are unchanged.

- Select individual PV generators that turn off at night. Count only their unavailable readings as zero under a confirmed below-horizon sun. Real readings, daylight checks and other meters remain unchanged.

# 0.0.8b4 — manual charging status

- Show MAN in both dashboard views while manual mode is selected, including during incomplete PV readings. Keep Fast/Slow visible and preserve the original diagnostic state.

# 0.0.8b3 — live power dashboard

- Card v22 can use an existing HA PV total for display. Individual inverter outages remain visible.
- When older backends omit Fast/Slow because one inverter is offline, compute both filters from normalized grid, EV and battery readings. Keep device commands and power-budget checks unchanged.

# 0.0.8b2 — public BETA

- Show genuine telemetry in the default dashboard while observing; optional laboratory stays separate.
- Persist wallbox profile and all operating preferences in HA, with a separate target SOC per vehicle. Never restore a start intent.
- Persist isolated preview preferences in the browser, including wallbox profile and vehicle target.
- Support multiple PV sources, separate grid import/export, explicit input signs and an optional correctly scoped house-load display.
- Make per-vehicle plugged-in reading assignment explicit in setup; retain manual selection for uncertain associations.
- Accept beta version strings in dashboard readiness checks and honor the configured native current minimum.

- Wait for unavailable storage-current readings and slow acknowledgements without interrupting an existing charge or increasing current. Explicit Stop and independent safety stops remain effective.
- Confirm storage writes from actual readback even if the vendor service later reports an error; retain the write journal until acknowledged.
- Preserve last genuine display readings through RCT data gaps with a visible hint; never substitute simulation data.
- Wait/retry for missing outputs during HA startup without overwriting saved preferences.
- Optional MAN battery use, SOC floor and discharge-current cap, sunrise AUTO/sunset MAN, and previous-controller interlock.
- Dashboard v21 uses the established card element name, avoiding hot-update configuration errors.

# 0.0.8b1 — public BETA

- Generic vehicle profiles and explicit optional HA output mapping.
- Native Start/Stop, mode, phase, current and target/reserve controls, with acknowledged command sequencing.
- Graphical live Bedienung bound only to the selected SCC entry; simulation remains separate.
- Source-aware house/vehicle SOC displays and setup handoff to native HA options.
- Three-phase SOC current adjustment follows the same stages as one phase, within physical limits.
- No production deployment or real hardware acceptance yet.

# Changelog

## 0.0.7 — unpublished HACS candidate

- HACS metadata and self-contained integration folder, including all dashboard assets.
- Serve bundled static frontend through HA; no extra file copying needed after HACS installation.
- Dashboard v12 adds a graphical Bedienung start tab. Existing six tabs remain. All new controls operate an isolated browser simulation.
- Auto-SOC guard also applies in the new AUTO preview; target-stop cancels pending phase proposals. Old laboratory and Python observer remain unchanged.
- Tested current/target changes preserve the virtual session; Stop takes precedence over phase switching.
- PVFlow-style energy diagram with owner-provided battery artwork, visible house-battery effective target and retained vehicle SOC hero.
- Preview supports 11/22 kW wallbox profiles (16/32 A), cable/hardware caps, and vehicle SOC steps of ten percentage points.
- HACS installation instructions and explicit single-controller takeover guidance for a future active release.
- Setup acceptance checklist separates implemented observation from pending output setup/control and automatic dashboard creation.

## 0.0.6 — unpublished candidate

- Generic HA entity feedback alongside go-e snapshots, read-only.
- Explicit units/booleans, phase/voltage consistency, oldest report age and skew checks; old entries keep go-e defaults.
- Dashboard v9 supports generic inputs. No device services.
- Retain v8 fix: rejected targets are not shown as accepted current targets.
- Reproducible installation/source artifacts, content checks and CI preparation.
- Current documentation replaces contradictory front-page development notes.

## 0.0.5

SOC curves/current rules, MAN vehicle-SOC/direct simulation, automatic phase timing and offline whole-day scenarios. Observer remains read-only.


Explicit running-session takeover: the Start control becomes Take over for a confirmed, fresh, already charging wallbox. This emits no start/stop output. A site may opt in with card option `auto_takeover_after_s: 3`: new slider interaction then adopts the ongoing session after 3 quiet seconds, rechecking feedback, connection, permission and measured charging power. Stop, leaving the card, entry changes or invalid feedback cancel this intent. Saved settings never schedule a new Start. A previously owned running session is reconciled on startup; explicit per-profile automatic takeover may adopt a freshly confirmed already-running charge. Current changes retain the configured current deadline from the last current preference change.
