# Measurement contract

## PV and house battery

Power: W or kW. SOC: %. Grid is measured at the whole-house connection and includes EV and battery. Configure whether positive grid power means import and positive battery power means charging.

`surplus = grid export + EV power − battery discharge`

Do not subtract the same household load twice. A hybrid inverter output including battery is not pure PV. DC readings require explicit conversion efficiencies; use AC measurements when available. Battery AC discharge ceiling is a limit, not measured discharge. Review all installation defaults.

The target may expose `calculation_valid`, `data_valid`, `holding_last`, `source_at` or `last_success_at`. A configured missing/invalid target never silently falls back to the fixed target.

## Individual HA charger entities (`feedback_mode: entities`)

| Setting | Meaning | Unit/state |
| --- | --- | --- |
| feedback_entity | Measured EV power; observer identity | W/kW, nonnegative |
| connected_entity | Vehicle plugged in | on/off |
| allowed_entity | Confirmed charging permission | on/off |
| fault_entity | Known charger fault; on means fault | on/off |
| current_entity | Confirmed current setting, not pending request | A, whole number |
| phases_entity | Confirmed active/configured phase count | 1 or 3, no unit |
| voltage_entity | Sum of active line-to-neutral voltages | V; approximately 230 for 1P, 690 for 3P |
| cable_entity | Confirmed cable ceiling | A |
| hardware_entity | Confirmed charger ceiling | A |

All six additional sources are mandatory. Unknown fault does not mean no fault. Two-phase operation, voltage/phase contradictions and duplicate assignments are rejected. Only explicit on/off states are accepted; other vendor enums need an adapter. Switch entities are **read**, never switched.

The oldest actual charger report bounds the snapshot; all parts must satisfy age and skew limits. An unchanged number with a fresh report is valid. `last_changed` is not measurement age. A template periodically republishing stale inputs is unsuitable. Devices whose HA entities update only on change may need integration-specific heartbeat/provenance support. Do not fabricate fresh boolean/limit reports to bypass the gate.

Missing voltage/phase information cannot yield a fully validated sample. No silent 230 V or no-fault assumption is made.

## go-e snapshot (`feedback_mode: goe`)

The feedback state is the actual snapshot time as Unix seconds. Attributes contain API-v2 `amp`, `psm`, `fsp`, `car`, `alw`, `err`, and `nrg` (index 11 total charging power W). No request is sent by this integration. Cable/hardware limits remain separate confirmed A sources. Existing entries keep this path.

## CPU and privacy

Configured source events are batched over 250 ms, with a single required deadline callback. No new periodic device polling. The optional 256-decision RAM journal is off by default. Diagnostic exports omit entity IDs/credentials but may reveal consumption and timestamps: review before sharing.


## Running-session continuity and preconditioning

An HA restart is not a Stop request. A previously owned running session is reconciled against fresh measured permission, EV power, current, phases and site-qualified vehicle identity. Confirmed current/phases become the startup baseline; unacknowledged old slider/phase commands are not replayed. Missing feedback waits without output changes. A physically stopped or waiting wallbox is never started from saved intent. An explicitly pending Stop remains effective.

Each vehicle profile may opt into `auto_takeover` for an already-running charge. It requires a fresh, unique wallbox/site-specific plug identity, fresh actual EV power above 50 W and the previous-controller interlock. It does not start an idle charger.

An optional per-vehicle `preheat_entity` / `preheat_value` authorizes preconditioning supply. A newly active, site-qualified signal may start the configured wallbox at its native minimum current, using the same SCC actuator and acknowledgement path. The grid switch never starts the climate itself. The separate vehicle button sends one start request. With current SOC and a confirmed reduced discharge current, the temporary grid override can operate below the normal charging reserve. Without this confirmation the reserve still applies. Current phases are retained. The normal user preferences and car target remain saved; the target may be exceeded only while this explicit preconditioning override is active. When preconditioning ends, a session created only for preheat stops; an existing session returns to its normal policy. The existing 30-minute bound prevents a stuck climate signal from holding the override indefinitely. Loading an ON at startup does not start an idle charger. Stop blocks preheat until a confirmed OFF/new cycle.

Sunrise/sunset do not alter an ongoing MAN session. The automatic mode is deferred until that session ends; an explicit mode choice cancels the deferred change.

Display Fast/Slow depend on measured grid, EV power and battery power, not on the availability of individual PV sources or actuator ownership. PV readings remain required where physical charging policy needs them. A display-only browser cache retains genuine power values and curve/filtered values across refresh; retained values are visibly labelled and never enter charging policy or replace wallbox feedback.

## Dashboard total and compatibility filters

The optional card setting `pv_display_entity` selects one total in W or kW in the same AC/DC domain as the configured PV readings. It is never added to the array or used as a control input. The original measurements remain individually diagnosable. If the total is unavailable, the card uses SCC telemetry or labels a retained value.

Before applying its display cache the card can fill missing Fast/Slow values from current AC telemetry. Grid import and battery charging are positive in this telemetry. No second efficiency conversion is applied. The simple policy only subtracts discharge. The SOC policy uses signed battery flow. Filters use the configured time constants and the HA diagnostic update timestamp. Repeated renders cannot advance the filters. An incomplete balance holds prior values and the next valid sample seeds both filters. Native filters take precedence.

The optional `pv_night_zero_entities` list must be a subset of configured PV sources. Only an explicit unavailable state with a non-restored below-horizon sun qualifies. Never refresh the timestamp of a real sample when adding a sleeping generator. The dashboard reads this setting from the integration. On older backends the same card setting affects display only.
