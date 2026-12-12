"""Explicit, restricted HA entity outputs. No arbitrary service names/templates."""

import re
from .core.vehicles import profiles

OUTPUT_DEFAULTS = {
    "control_enabled": False,
    "exclusive_control_confirmed": False,
    "allow_output": "",
    "current_output": "",
    "phase_output": "",
    "allow_on": "on",
    "allow_off": "off",
    "phase_one": "1",
    "phase_three": "3",
    "vehicle_profiles": [],
    "pv_peak_w": 10000.0,
    "battery_current_output": "",
    "battery_reduced_current_a": 0.5,
}


def validate_outputs(raw):
    d = OUTPUT_DEFAULTS | {k: raw[k] for k in OUTPUT_DEFAULTS if k in raw}
    for key in ("control_enabled", "exclusive_control_confirmed"):
        if type(d[key]) is not bool:
            raise ValueError("invalid_boolean")
    for key, domains in (("allow_output", "switch|select"), ("current_output", "number"), ("phase_output", "select"), ("battery_current_output", "number")):
        if not isinstance(d[key], str) or d[key] and not re.fullmatch(r"(?:" + domains + r")\.[a-z0-9_]+", d[key]):
            raise ValueError("invalid_output")
    for key in ("allow_on", "allow_off", "phase_one", "phase_three"):
        if not isinstance(d[key], str) or not 1 <= len(d[key]) <= 80:
            raise ValueError("invalid_output")
    if type(d["pv_peak_w"]) not in (int, float) or not 500 <= d["pv_peak_w"] <= 100000:
        raise ValueError("invalid_settings")
    if type(d["battery_reduced_current_a"]) not in (int, float) or not 0 <= d["battery_reduced_current_a"] <= 2:
        raise ValueError("invalid_settings")
    d["vehicle_profiles"] = profiles(d["vehicle_profiles"])
    if d["control_enabled"]:
        if not d["exclusive_control_confirmed"] or not all(
            d[k] for k in ("allow_output", "current_output", "phase_output")
        ):
            raise ValueError("control_confirmation_required")
        if d["allow_on"] == d["allow_off"] or d["phase_one"] == d["phase_three"]:
            raise ValueError("invalid_output")
        if len({d[k] for k in ("allow_output", "current_output", "phase_output")}) != 3:
            raise ValueError("duplicate_output")
    return d


def output_call(d, output):
    entity = d[{"allow": "allow_output", "current": "current_output", "phases": "phase_output"}[output.kind]]
    domain = entity.split(".")[0]
    if output.kind == "allow" and domain == "switch":
        return domain, "turn_on" if output.value else "turn_off", {"entity_id": entity}
    if output.kind == "current":
        return "number", "set_value", {"entity_id": entity, "value": output.value}
    option = (
        d["allow_on" if output.value else "allow_off"]
        if output.kind == "allow"
        else d["phase_one" if output.value == 1 else "phase_three"]
    )
    return "select", "select_option", {"entity_id": entity, "option": option}


def check_outputs(hass, d, entry_id=None):
    check_vehicles(hass, d)
    if not d["control_enabled"]:
        return
    if d["battery_current_output"]:
        row = hass.states.get(d["battery_current_output"])
        cap = d["battery_reduced_current_a"]
        if not row or row.attributes.get("unit_of_measurement") != "A" or not row.attributes.get("min", 99) <= cap <= row.attributes.get("max", -1):
            raise ValueError("invalid_output")
        step = float(row.attributes.get("step", 1))
        if step <= 0 or abs((cap-row.attributes.get("min", 0))/step-round((cap-row.attributes.get("min", 0))/step)) > 1e-6:
            raise ValueError("invalid_output")
        if d["battery_current_output"] in {d[k] for k in ("allow_output", "current_output", "phase_output")}:
            raise ValueError("duplicate_output")
    from homeassistant.helpers import entity_registry

    registry = entity_registry.async_get(hass)
    ids = {d[k] for k in ("allow_output", "current_output", "phase_output", "battery_current_output") if d[k]}
    for other in hass.config_entries.async_entries("carcharge_observer"):
        if other.entry_id == entry_id:
            continue
        old = dict(other.data) | dict(other.options)
        if old.get("control_enabled") and ids.intersection(
            old.get(k) for k in ("allow_output", "current_output", "phase_output", "battery_current_output")
        ):
            raise ValueError("output_already_owned")
    for entity in ids:
        row = hass.states.get(entity)
        registered = registry.async_get(entity)
        if registered and registered.platform == "carcharge_observer":
            raise ValueError("self_reference")
        if row is None:
            raise ValueError("source_missing")
        if entity.startswith("select."):
            values = (
                [d["phase_one"], d["phase_three"]] if entity == d["phase_output"] else [d["allow_on"], d["allow_off"]]
            )
            if any(v not in row.attributes.get("options", []) for v in values):
                raise ValueError("output_options_invalid")
        if entity == d["current_output"]:
            if (
                row.attributes.get("unit_of_measurement") != "A"
                or float(row.attributes.get("min", 65)) > d["min_current_a"]
                or float(row.attributes.get("max", 0)) < d["max_current_a"]
            ):
                raise ValueError("output_current_invalid")
            step = float(row.attributes.get("step", 1))
            if not 0 < step <= 1 or abs(1 / step - round(1 / step)) > 1e-6:
                raise ValueError("output_current_invalid")


def check_vehicles(hass, d):
    from homeassistant.helpers import entity_registry

    registry = entity_registry.async_get(hass)
    for profile in d["vehicle_profiles"]:
        for key in ("soc_entity", "identity_entity", "preheat_entity", "preheat_button"):
            entity = profile.get(key, "")
            if not entity:
                continue
            row = hass.states.get(entity)
            registered = registry.async_get(entity)
            if registered and registered.platform == "carcharge_observer":
                raise ValueError("self_reference")
            if row is None:
                raise ValueError("source_missing")
            if key == "soc_entity" and row.attributes.get("unit_of_measurement") != "%":
                raise ValueError("source_unit_invalid")
