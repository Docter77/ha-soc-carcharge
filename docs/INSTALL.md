# Install and commission SCC

**0.0.8b12 is an experimental BETA pre-release.** These steps describe supervised commissioning on a separate test installation. Physical charging and phase switching have not yet been accepted on hardware.

## Install through HACS

1. Add `https://github.com/Docter77/ha-soc-carcharge` in HACS → Custom repositories, type Integration. No catalog inclusion is claimed.
2. Enable beta/pre-release versions in HACS and download `v0.0.8b12`. Restart Home Assistant yourself if required; SCC never restarts it.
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

`/carcharge_observer_static/carcharge-debug-card-v30.js`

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

Select **Klima stoppen** next to **Sofort** when the connected Mercedes reports active preconditioning. Wait for vehicle feedback. This preserves scheduled departures. The primary **STOP** controls the wallbox separately.


### Schedule one departure

In **Abfahrt** select the weekday with its date and the local time, then press **Planen**. HA holds a future appointment until its time next occurs on the selected date. It checks the connected vehicle again before submitting. Check the feedback beside the button. A local reservation or a sent request alone is no confirmation from the vehicle. Existing weekly profiles remain untouched.
