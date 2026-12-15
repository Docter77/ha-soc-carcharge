# SCC contributor notes

- Ask the user for explicit permission before every Home Assistant restart. A general installation or access authorization does not replace this approval.

- Keep the integration generic. Never commit household IPs, real vehicle identifiers, credentials or private HA configuration. Site mappings belong in that installation's private README.
- Read README.md and docs/INPUTS.md before changing input semantics. PV sources may be multiple; never add a total to its components. Grid includes EV and storage; do not subtract household consumption twice. Preserve explicit signs and real source timestamps.
- Keep carcharge_core and the bundled core byte-identical. Keep canonical frontend assets and their packaged copies synchronized. Include every imported asset in tools/build_release.py.
- Live observation is genuine telemetry with no charger start/stop capability. Laboratory state stays separate. Saved preferences must never start a stopped wallbox. A journaled running session may be reconciled only against fresh actual charging feedback, preserving confirmed current and phases.
- Preserve per-vehicle SOC targets, selected vehicle, current, phases, wallbox profile and manual battery settings across reload/restart.
- A generic Mercedes plugged-in reading is not automatically a wallbox-specific identity. Require an explicit association or manual selection; lock that selection for an owned session.
- Only one writer may own a wallbox. Map outputs explicitly. Honor native current bounds, measured hardware/cable limits and fresh feedback; service return alone is not acknowledgement.
- Distinguish the charger minimum, SCC minimum, current setpoint and maximum. The slider follows the SCC number entity. Verify both native lower bounds and preserve the selected current when lowering the minimum.
- Optional battery caps require a writable A-valued entity, a journal before transport and readback. Restore only SCC's own changes; never overwrite another writer. The 0.5 A cap is not zero battery power.
- Unavailable storage-limit telemetry must never interrupt an existing charge. Wait with the last confirmed wallbox state, without starts, current increases or phase changes. Keep explicit Stop and independent safety stops effective. Do not turn a data gap into a forced-stop timeout.
- Failed initialization must never overwrite saved preferences. Wait/retry for unavailable mapped outputs at startup; preserve preferences even if storage cannot be read.
- Sunrise/sunset may select AUTO/MAN but never arm an idle session. Unloading/reconfiguring an owned session requires a confirmed stop.
- Validate with Python and Node tests, the release build and native HA tests in a disposable offline container. Never run tests against a production HA configuration. Report the scope of any real hardware validation honestly.

- Continuous display calculations must work in MAN, idle and external charging without gaining actuator ownership. Keep actual AUTO decision values authoritative during an owned AUTO session.
- Treat a user current preference separately from physical hardware/cable ceilings so reductions also honor the requested delay. Actual physical reductions remain immediate.
- In vehicle AUTO, display the resolved vehicle and bind target edits to that profile's saved target. A shared vehicle must qualify at this installation's location. Unknown primary signals must not become a fallback car.
- The inspected Mercedes coupler enum is 0=both ends plugged, 2=unplugged; verify provider enum documentation. Do not copy household vehicle photos/license plates into the public bundle.


Explicit running-session takeover: the Start control becomes Take over for a confirmed, fresh, already charging wallbox. This emits no start/stop output. A site may opt in with card option `auto_takeover_after_s: 3`: new slider interaction then adopts the ongoing session after 3 quiet seconds, rechecking feedback, connection, permission and measured charging power. Stop, leaving the card, entry changes or invalid feedback cancel this intent. Saved settings never schedule a new Start. A previously owned running session is reconciled on startup; explicit per-profile automatic takeover may adopt a freshly confirmed already-running charge. Current changes retain the configured current deadline from the last current preference change.

- A restart is not Stop. Reconcile only genuinely running owned sessions to actual current/phases; never replay saved Start into a stopped wallbox. Durable explicit Stop still wins.
- Per-profile automatic takeover is opt-in and requires unique fresh site identity plus confirmed actual charging. Preconditioning starts are a separate explicit opt-in via the vehicle reading, use native minimum current, preserve phases and are blocked by Stop until a new confirmed cycle.
- Sunrise/sunset must defer changes to an ongoing MAN session until it ends; manual choices cancel pending solar mode.
- Fast/Slow display calculation must not depend on PV panel availability. Keep canonical/bundled line endings identical in the committed Git objects, not just the working copy.

- Dashboard v24 may show an optional PV aggregate. Keep it separate from the individual budget sources. Test idle, zero, signed battery power, incomplete readings, repeated timestamps and native filter priority. Never feed cached measurements to display calculations or charging policy.

- Use the selected charging mode for the PV status in both dashboard views. MAN overrides the displayed model command only. Preserve raw diagnostics, filter values and the actual AUTO command.

- Sleeping generators are an explicit opt-in subset of PV inputs. Never generalize the night rule to daytime, unknown states, grid or storage. Preserve the age of all actual samples.

- Mercedes determines the climate start from the requested single departure. Never calculate an SCC lead time or send a start when the dashboard time field changes. Confirm device, entry and local identity again before submission. Keep weekly plans untouched. Test with simulated commands only.

- Preserve MBAPI2020 registry identifier casing when resolving entities. Use uppercase VINs for the case-sensitive service lookup. Test lowercase IDs, mismatched devices and mismatched integration entries.

- Resolve the dedicated Mercedes immediate climate stop button on the same device and account. Require confirmed active climate and site identity. Keep charger Stop and departure cancellation separate.

- For a dated single departure, use the HA site calendar and the same local vehicle. Submit the clock only at its next matching occurrence, preserve queued dates over restart, consume the request before transport, and never retry a failed vehicle command. Distinguish a local date, time-only feedback and a complete vehicle timestamp. Test midnight, time changes and cancellation.
