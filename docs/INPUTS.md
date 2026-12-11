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
