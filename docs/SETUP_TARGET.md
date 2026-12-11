# Target installation and setup experience

This is the product acceptance checklist, **not a claim that active control already exists**. Local 0.0.8 includes opt-in native outputs and a live dashboard; separate-hardware commissioning remains outstanding.

1. Install the integration from HACS, initially as a custom repository. Restart HA when requested; the integration never restarts it automatically.
2. Add SCC through Settings → Devices & services. No personal YAML package, entity names, shell scripts or AppDaemon dependency.
3. Choose observation or control. Observation is the initial default. Control requires explicit output mapping and exclusive-control confirmation.
4. Select PV/grid/battery input entities and their units/signs. SOC curves are the principal mode; basic surplus is optional. Battery is optional for surplus-only use.
5. Select wallbox feedback and outputs through setup: start/stop, current, phase, including explicit select options where required. A device brand alone must not select physical targets or guess option meanings.
6. Select optional vehicle SOC and its matching vehicle. MAN then offers vehicle SOC target; without suitable SOC it offers phase/current/on/off. MAN does not mean a manual house-battery SOC target.
7. Enter hardware, cable, installation and phase limits. Compare measured signs, source freshness and actual states in a read-only check.
8. Before enabling control, identify and disable the previous charging writer/automations for that wallbox, including scheduled starts, phase rules and app-based automatic charging. Retain independent safety devices and deliberately reviewed safety interlocks. Do not blanket-disable unrelated automations. One active controller at a time.
9. Explicitly activate control, initially stopped. Installation/restart/setup completion must not start a car implicitly. Test start, current acknowledgement, stop and phase change on the selected charger, with a clear way to disable SCC and restore the previous controller.
10. Use one dashboard for MAN, PV, ON/HOLD/OFF, source diagnostics and the two SOC curves. Bundle its assets with the HACS installation; target automatic dashboard/resource provisioning without copying files. Registration/provisioning remains pending in 0.0.8 (bundled assets and a stable resource URL are implemented).

Automatic phase changes remain at least 360 seconds apart. A manual request can bypass this time lock, never the stop/current-free/acknowledgement sequence. Existing installation-specific values are never preselected on a different HA server.

## Delivery gates

- HACS folder layout/metadata and self-contained frontend: prepared locally.
- Config flow and options for reading inputs, diagnostics and simulation: implemented.
- Configurable outputs, command acknowledgement, restart-to-stop reconciliation, vehicle add/edit/remove steps and graphical HA control: implemented and isolated-tested.
- More guided measurement setup, automatic dashboard provisioning and external-controller conflict detection: pending.
- Published GitHub repository, released beta and actual HACS download/install check: pending.
- A clean install on a separate HA instance and a real controlled charging cycle: pending.
