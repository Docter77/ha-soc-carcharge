# Install and commission SCC

**0.0.8b16 is an experimental BETA pre-release.** These steps describe supervised commissioning on a separate test installation. Physical charging and phase switching have not yet been accepted on hardware.

## Install through HACS

1. Add `https://github.com/Docter77/ha-soc-carcharge` in HACS → Custom repositories, type Integration. No catalog inclusion is claimed.
2. Enable beta/pre-release versions in HACS and download `v0.0.8b16`. Restart Home Assistant yourself if required; SCC never restarts it.
3. Settings → Devices & services → Add integration → **SCC – SOC CarCharge**. The stable technical domain remains `carcharge_observer`.
4. Choose existing measurement entities using [Measurements](INPUTS.md). Select go-e snapshots or generic feedback. Confirm units, signs and feedback meanings.
5. Choose house-battery SOC curves or simple surplus. Enter actual inverter and current limits, including one-/three-phase limits. For a 22 kW charger, 32 A is valid only when charger, cable and installation all permit it; setup does not infer that from the charger name.
6. Initially leave control disabled. Check readings and decisions in the diagnostics.

## Vehicles

Select Configure vehicles in setup/options. Add, edit or remove named profiles in the following step. No manufacturer-specific names are required.

Each profile can have a SOC percentage entity and an optional identity entity/value that uniquely associates that car with this wallbox. A general car-charging flag might refer to a public charger; it is not sufficient unless its meaning is specific to this charging point. Otherwise select the car manually before Start.

Automatic selection requires one unambiguous match. A manual selection conflicting with another detected car is rejected. Stop and wait for confirmation before changing the session vehicle. Missing configured SOC does not silently select a different car or fall back to unlimited charging. A profile deliberately without SOC uses phase/current/start/stop.

## Enable control on a separate test installation

1. Disable the previous charging writer for that wallbox: charging automations/scripts, other load controllers and competing schedules. Preserve independently reviewed safety interlocks. Keep a documented way to restore the previous controller. Only one controller may write.
2. In SCC options select the permission output (switch/select), current output (number in A) and phase output (select). Map the actual select options to allowed/stopped and 1/3 phases. SCC does not guess arbitrary option meanings.
3. Confirm exclusive control and enable SCC control. It starts disarmed. Source/output validation must succeed. It does not adopt external charging on HA startup; an explicit Take over action or newly operated slider with the optional quiet-time setting can adopt a freshly confirmed running session.
4. Choose MAN, the correct vehicle, 1 PH and the installation's minimum permitted current. Press Start and verify the actual wallbox/car response. Press Stop and verify confirmed current-free state.
5. Separately test current changes, selected vehicle SOC, disconnection, telemetry loss and recovery. Test phase switching only on hardware that supports it, with stop/current-free/phase confirmation.
6. Restore observation mode or the previous controller if commissioning fails. Stop and confirm before setup changes, reload or removal. Following a restart SCC reconciles a previously owned running session to fresh measured current/phases without a restart-induced stop; a stopped wallbox stays stopped.

Generic output entities must actually control the selected charger, with separate trustworthy feedback. Mapping a helper alone is not proof of device operation. SCC checks duplicate output ownership between its own instances, not all third-party controllers.

## Dashboard

HACS bundles the assets. After loading the integration, add this module in dashboard resources:

`/carcharge_observer_static/carcharge-debug-card-v34.js`

Add a manual card:

```yaml
type: custom:smart-car-charge-dashboard
```

Optional card setting `pv_display_entity: sensor.pv_total` selects a total in W or kW for display only. Replace the example with your own sensor. Update the existing resource instead of registering two versions.

With multiple entries select the intended instance in Diagnose, or fix the card to its configuration entry ID:

```yaml
type: custom:smart-car-charge-dashboard
entry_id: your_configuration_entry_id
```

A missing fixed entry does not fall back to another controller. Control entities are resolved through registry identity, so renamed entities remain supported.

An active instance shows live Bedienung with MAN/AUTO, phase, current, vehicle target and house target/reserve. A target provided by an external sensor is displayed, with local target editing disabled. Confirmed measurements determine the display; sending a service is not treated as device confirmation. Charged energy is not invented when no energy source exists.

An observation-only instance shows genuine telemetry and saved preferences without wallbox commands. The laboratory is hidden unless explicitly enabled. Ladelabor always remains isolated browser simulation. The Einrichtung tab links to native HA options for sources, outputs and vehicle profiles. Resource/card registration is currently manual.

On upgrade replace the old resource URL rather than loading two card versions. Refresh the browser. Do not copy separate frontend files; they are inside the integration.

## Manual package installation

Copy only `custom_components/carcharge_observer` from the tested installation ZIP into HA's configuration directory, including its frontend folder. Restart HA yourself and follow the same setup. The optional old www/carcharge copy is unnecessary.

## Remove

Stop and await confirmation if SCC owns a session. Remove the entry and dashboard resource/card, then remove the HACS integration and restart HA yourself when required. Deliberately restore your previous controller if desired. Setup never disables it automatically.


### Start vehicle climate
**PreCond starten** sends one request to the confirmed local vehicle. Require a site-qualified plug sensor and fresh off/on climate status. For MBAPI2020 SCC matches the native immediate start button by device, vehicle identifier and integration entry. For other providers select the climate start button of the same device in the profile. The separate grid switch permits minimum charging on a new climate cycle. With grid support disabled the car may consume its own battery. Stopping charging does not stop the vehicle climate. Observation has no vehicle commands.

### Stop preconditioning

Select **Stop** next to **Sofort** when the connected Mercedes reports active preconditioning. Wait for vehicle feedback. This preserves scheduled departures. The primary **STOP** controls the wallbox separately.


### Schedule one departure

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
