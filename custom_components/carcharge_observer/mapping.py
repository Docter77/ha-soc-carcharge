"""Read existing HA states only; malformed input becomes an explicit blocker."""

from .core.normalize import InvalidData, integer, number, parse_goe, power_reading
from .core.policy import Charger, Mode, Reading, Snapshot


def aggregate_power(states, entities, *, invert=False, max_skew=10):
    readings = [power(states, entity, invert) for entity in entities]
    if not readings or max(x.observed_at for x in readings) - min(x.observed_at for x in readings) > max_skew:
        raise InvalidData("power_sources_not_aligned")
    return Reading(sum(x.value for x in readings), min(x.observed_at for x in readings))


def pv_power(states, settings, cfg, now):
    """Only explicitly selected generators can sleep at night. Keep real sample times."""
    entities = settings["pv_entities"] or [settings["pv_entity"]]
    selected = settings.get("pv_night_zero_entities", [])
    sun = states.get("sun.sun") if selected else None
    if sun and sun.state == "below_horizon" and not sun.attributes.get("restored"):
        entities = [
            entity for entity in entities
            if entity not in selected or getattr(states.get(entity), "state", None) != "unavailable"
        ]
        if not entities:
            return Reading(0, now)
    return aggregate_power(
        states, entities, invert=not settings["pv_generation_positive"], max_skew=cfg.power_max_skew_s
    )


def grid_power(states, settings, cfg):
    if settings["grid_mode"] == "signed":
        if settings["grid_entities"]:
            return aggregate_power(states, settings["grid_entities"], invert=settings["grid_import_positive"], max_skew=cfg.power_max_skew_s)
        return power(states, settings["grid_entity"], settings["grid_import_positive"])
    incoming = power(states, settings["grid_import_entity"], not settings["import_source_positive"])
    outgoing = power(states, settings["grid_export_entity"], not settings["export_source_positive"])
    if incoming.value < 0 or outgoing.value < 0:
        raise InvalidData("split_grid_sign_invalid")
    if abs(incoming.observed_at - outgoing.observed_at) > cfg.power_max_skew_s:
        raise InvalidData("power_sources_not_aligned")
    return Reading(outgoing.value - incoming.value, min(incoming.observed_at, outgoing.observed_at))


def state(states, entity_id):
    row = states.get(entity_id)
    if row is None or row.state in ("unknown", "unavailable") or row.attributes.get("restored", False) is not False:
        raise InvalidData("source_unavailable")
    return row


def timestamp(row):
    # Only direct telemetry sources are supported; held templates are unsuitable.
    reported = getattr(row, "last_reported", None)
    if reported is None:
        raise InvalidData("source_timestamp_missing")
    return reported.timestamp()


def scalar(states, entity_id, now, max_age, low, high, unit):
    row = state(states, entity_id)
    if row.attributes.get("unit_of_measurement") != unit:
        raise InvalidData("source_unit_invalid")
    r = Reading(number(row.state), timestamp(row))
    if not r.valid(now, max_age, low, high):
        raise InvalidData("source_stale_or_invalid")
    return r


def power(states, entity_id, invert):
    row = state(states, entity_id)
    return power_reading(row.state, row.attributes.get("unit_of_measurement"), timestamp(row), invert=invert)


def generic_feedback(states, settings, cfg, now, cable, hardware):
    """Existing HA entities only; oldest actual report bounds the whole snapshot.

    voltage_entity is the SUM of the active L-N voltages (e.g. 230 or 690 V),
    never a silently assumed voltage. Booleans must be explicit on/off states.
    """
    from .settings import GENERIC

    rows = {k: state(states, settings[k]) for k in ("feedback_entity",) + GENERIC}
    stamps = [timestamp(row) for row in rows.values()]
    if max(stamps) - min(stamps) > cfg.power_max_skew_s:
        raise InvalidData("feedback_samples_not_aligned")
    for stamp in stamps:
        if not Reading(0, stamp).valid(now, cfg.charger_max_age_s, 0, 0):
            raise InvalidData("feedback_stale_or_invalid")
    flags = []
    for key in ("connected_entity", "allowed_entity", "fault_entity"):
        if rows[key].state not in ("on", "off"):
            raise InvalidData("invalid_feedback_state")
        flags.append(rows[key].state == "on")
    current = scalar(states, settings["current_entity"], now, cfg.charger_max_age_s, 0, 64, "A")
    voltage = scalar(states, settings["voltage_entity"], now, cfg.charger_max_age_s, 180, 780, "V")
    phases = integer(rows["phases_entity"].state)
    if phases not in (1, 3) or not 180 * phases <= voltage.value <= 260 * phases:
        raise InvalidData("phase_voltage_invalid")
    if rows["phases_entity"].attributes.get("unit_of_measurement") not in (None, ""):
        raise InvalidData("source_unit_invalid")
    ev = power(states, settings["feedback_entity"], False)
    if not ev.valid(now, cfg.charger_max_age_s, 0, 50000):
        raise InvalidData("ev_power_invalid")
    charger = Charger(
        min(stamps), flags[0], flags[1], integer(current.value), phases,
        voltage.value, integer(cable.value), integer(hardware.value), error=flags[2],
    )
    if not charger.valid(now, cfg):
        raise InvalidData("feedback_stale_or_invalid")
    return charger, ev


def target_settings(settings, prefs):
    """Fixed target bypasses only the external reading, never the SOC curves."""
    if prefs.get("house_target_mode") == "Fix" and settings.get("battery_target_entity"):
        return {**settings, "battery_target_entity": ""}
    return settings


def build_snapshot(states, settings, cfg, now):
    issues = []
    try:
        feedback = state(states, settings["feedback_entity"])
        cable = scalar(states, settings["cable_entity"], now, cfg.power_max_age_s, 6, 64, "A")
        hardware = scalar(states, settings["hardware_entity"], now, cfg.power_max_age_s, 6, 64, "A")
        if settings["feedback_mode"] == "entities":
            charger, ev = generic_feedback(states, settings, cfg, now, cable, hardware)
        else:
            goe = parse_goe(
                feedback.attributes,
                observed_at=number(feedback.state),
                now=now,
                cable_limit_a=integer(cable.value),
                hardware_limit_a=integer(hardware.value),
                config=cfg,
            )
            charger, ev = goe.charger, goe.power
    except (InvalidData, ValueError, TypeError, OverflowError) as exc:
        issues.append("charger:" + str(exc))
        # Missing telemetry must not acquire a fresh timestamp on every check.
        charger, ev = Charger(0, None, None, 0, 0, 0, 0, 0, error=None), None
    try:
        grid = grid_power(states, settings, cfg)
    except (InvalidData, ValueError, TypeError, OverflowError) as exc:
        issues.append("grid:" + str(exc))
        grid = None
    has_battery = bool(settings["battery_power_entity"])
    battery_power = battery_soc = None
    if has_battery:
        try:
            battery_power = power(states, settings["battery_power_entity"], settings["battery_charge_positive"])
            battery_soc = scalar(states, settings["battery_soc_entity"], now, cfg.power_max_age_s, 0, 100, "%")
        except (InvalidData, ValueError, TypeError, OverflowError) as exc:
            issues.append("battery:" + str(exc))
            # Do not silently drop a configured house battery.
            battery_power = battery_soc = None
    battery_target = None
    target_configured = settings["target_mode"] == "curve" and bool(settings["battery_target_entity"])
    if target_configured:
        try:
            battery_target = scalar(states, settings["battery_target_entity"], now, cfg.target_max_age_s, 0, 1000, "%")
            row = states.get(settings["battery_target_entity"])
            # Honor explicit model validity and actual success time when provided.
            if (
                row.attributes.get("data_valid") in (False, "off")
                or row.attributes.get("holding_last") in (True, "on")
                or row.attributes.get("calculation_valid") in (False, "off")
            ):
                raise InvalidData("target_model_invalid")
            if row.attributes.get("target_unreachable") in (True, "on"):
                # Preserve an explicitly reported unreachable target; never lose it to source clamping.
                original = number(row.attributes.get("source_b_soc"))
                battery_target = Reading(original, battery_target.observed_at)
            stamp = row.attributes.get("source_at", row.attributes.get("last_success_at"))
            if stamp is not None:
                from datetime import datetime

                at = (
                    float(stamp)
                    if isinstance(stamp, (int, float))
                    else datetime.fromisoformat(str(stamp).replace("Z", "+00:00")).timestamp()
                )
                battery_target = Reading(battery_target.value, at)
        except (InvalidData, ValueError, TypeError, OverflowError) as exc:
            issues.append("target:" + str(exc))
            battery_target = None
    pv_reading = discharge_limit = None
    limit_configured = cfg.soc_current_enabled and bool(settings["discharge_limit_entity"])
    if cfg.soc_current_enabled:
        try:
            pv_reading = pv_power(states, settings, cfg, now)
            if limit_configured:
                discharge_limit = power(states, settings["discharge_limit_entity"], False)
        except (InvalidData, ValueError, TypeError, OverflowError) as exc:
            issues.append("physical_budget:" + str(exc))
    existing = None
    if settings["existing_target_entity"]:
        try:
            existing = scalar(states, settings["existing_target_entity"], now, cfg.power_max_age_s, 0, 64, "A").value
        except (InvalidData, ValueError, TypeError, OverflowError):
            issues.append("comparison:target_unavailable")
    # Counterfactual PV analysis only: this ownership exists ONLY in the model.
    # No ownership helper, charger service or executor is registered.
    snapshot = Snapshot(
        now,
        Mode.PV,
        charger,
        grid,
        ev,
        battery_power,
        has_battery,
        battery_soc,
        owner="carcharge",
        reconciled=True,
        battery_target_soc=battery_target,
        target_source_configured=target_configured,
        pv_power_w=pv_reading,
        discharge_limit_w=discharge_limit,
        discharge_limit_configured=limit_configured,
    )
    return snapshot, tuple(issues), existing
