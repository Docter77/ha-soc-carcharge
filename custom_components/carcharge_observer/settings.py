"""Validated source configuration, free of installation-specific identifiers."""

import re
from .core.policy import Config
from .outputs import validate_outputs

DOMAIN = "carcharge_observer"
VERSION = "0.0.8b14"
REQUIRED = ("feedback_entity", "cable_entity", "hardware_entity")
GENERIC = (
    "connected_entity",
    "allowed_entity",
    "fault_entity",
    "current_entity",
    "phases_entity",
    "voltage_entity",
)
BOOLEAN_SOURCES = ("connected_entity", "allowed_entity", "fault_entity", "external_controller_entity")


def live_options_only(old, new):
    """Only opt-in flags on existing PV sources and optional vehicle metadata may change live."""
    def base(settings):
        profiles=[{k:v for k,v in p.items() if k not in ('preheat_entity','preheat_value','auto_takeover')}
                  for p in settings['vehicle_profiles']]
        return settings | {'vehicle_profiles':profiles, 'pv_night_zero_entities':[]}
    return (base(old)==base(new) and all(bool(a.get('preheat_entity')) == bool(b.get('preheat_entity'))
            for a,b in zip(old['vehicle_profiles'],new['vehicle_profiles'])))
FEEDBACK_MODES = ("goe", "entities")
OPTIONAL = (
    "grid_entity", "grid_import_entity", "grid_export_entity", "house_entity", "external_controller_entity",
    "battery_power_entity",
    "battery_soc_entity",
    "existing_target_entity",
    "pv_entity",
    "battery_target_entity",
    "discharge_limit_entity",
) + GENERIC
DERIVED = ("reserve_enabled", "full_battery_enabled", "soc_current_enabled", "target_enabled")
TARGET_MODES = ("curve", "surplus")
DEFAULTS = {
    "grid_mode": "signed",
    "import_source_positive": True,
    "export_source_positive": True,
    "pv_generation_positive": True,
    "house_consumption_positive": True,
    "house_includes_ev": True,
    "feedback_mode": "goe",
    "target_mode": "legacy",
    "grid_import_positive": True,
    "battery_charge_positive": False,
    "max_current_a": 16,
    "margin_w": 200.0,
    "start_delay_s": 60.0,
    "stop_delay_s": 60.0,
    "data_grace_s": 120.0,
    "power_max_age_s": 60.0,
    "charger_max_age_s": 20.0,
    "power_max_skew_s": 10.0,
    "reserve_enabled": False,
    "reserve_pct": 30.0,
    "reserve_restart_gap_pct": 2.0,
    "full_battery_enabled": False,
    "full_battery_soc_pct": 96.0,
    "full_battery_release_gap_pct": 2.0,
    "current_change_delay_s": 40.0,
    "min_current_a": 6,
    "soc_current_enabled": False,
    "one_phase_max_current_a": 16,
    "three_phase_max_current_a": 16,
    "inverter_ac_limit_w": 6000.0,
    "battery_discharge_limit_w": 0.0,
    "pv_power_is_dc": False,
    "pv_conversion_efficiency": 1.0,
    "target_enabled": False,
    "target_soc_pct": 70.0,
    "target_offset_pct": 0.0,
    "battery_min_soc_pct": 10.0,
    "battery_max_soc_pct": 100.0,
    "curve_scale": 1.0,
    "battery_charge_limit_w": 6000.0,
    "target_max_age_s": 900.0,
    "surplus_fast_tau_s": 20.0,
    "surplus_slow_tau_s": 90.0,
    "battery_power_is_dc": False,
    "battery_conversion_efficiency": 1.0,
    "record_replay": False,
}


def validate(raw):
    d = DEFAULTS | raw
    pv_entities = raw.get("pv_entities", [])
    grid_entities = raw.get("grid_entities", [])
    night_zero = raw.get("pv_night_zero_entities", [])
    for entities in (pv_entities, grid_entities, night_zero):
        if not isinstance(entities, list) or len(entities) > 32 or any(not isinstance(x, str) or not re.fullmatch(r"(?:sensor|number)\.[a-z0-9_]+", x) for x in entities) or len(set(entities)) != len(entities):
            raise ValueError("invalid_pv_sources")
    if not isinstance(pv_entities, list) or len(pv_entities) > 32 or len(set(pv_entities)) != len(pv_entities):
        raise ValueError("invalid_pv_sources")
    if any(not isinstance(x, str) or not re.fullmatch(r"(?:sensor|number)\.[a-z0-9_]+", x) for x in pv_entities):
        raise ValueError("invalid_pv_sources")
    if d["grid_mode"] not in ("signed", "separate"):
        raise ValueError("invalid_grid_mode")
    for key in REQUIRED + OPTIONAL:
        value = d.get(key, "")
        if not isinstance(value, str) or (key in REQUIRED and not value):
            raise ValueError("invalid_source")
        pattern = (
            r"(?:binary_sensor|switch|input_boolean)\.[a-z0-9_]+"
            if key in BOOLEAN_SOURCES
            else r"(?:sensor|number|input_number)\.[a-z0-9_]+"
            if key == "battery_target_entity"
            else r"(?:sensor|number)\.[a-z0-9_]+"
        )
        if value and not re.fullmatch(pattern, value):
            raise ValueError("invalid_source")
        if value.startswith(("sensor.carcharge_observer_", "number.carcharge_observer_")):
            raise ValueError("self_reference")
        d[key] = value
    if not set(night_zero).issubset(pv_entities or [d["pv_entity"]]):
        raise ValueError("invalid_pv_sources")
    if d["feedback_mode"] not in FEEDBACK_MODES:
        raise ValueError("invalid_settings")
    if d["grid_mode"] == "signed" and not (d["grid_entity"] or grid_entities):
        raise ValueError("grid_source_required")
    if d["grid_mode"] == "separate" and (not d["grid_import_entity"] or not d["grid_export_entity"] or d["grid_import_entity"] == d["grid_export_entity"]):
        raise ValueError("grid_pair_required")
    if d["feedback_mode"] == "entities":
        if not all(d[k] for k in GENERIC):
            raise ValueError("generic_sources_required")
        if len({d[k] for k in REQUIRED + GENERIC}) != len(REQUIRED + GENERIC):
            raise ValueError("duplicate_source")
    if len({d[k] for k in REQUIRED}) != len(REQUIRED):
        raise ValueError("duplicate_source")
    for key in (
        "grid_import_positive",
        "battery_charge_positive",
        "reserve_enabled",
        "full_battery_enabled",
        "target_enabled",
        "soc_current_enabled",
        "pv_power_is_dc",
        "battery_power_is_dc",
        "record_replay",
        "import_source_positive", "export_source_positive", "pv_generation_positive", "house_consumption_positive", "house_includes_ev",
    ):
        if type(d[key]) is not bool:
            raise ValueError("invalid_boolean")
    if bool(d["battery_power_entity"]) != bool(d["battery_soc_entity"]):
        raise ValueError("battery_pair_required")
    if (d["reserve_enabled"] or d["full_battery_enabled"] or d["target_enabled"]) and not d["battery_soc_entity"]:
        raise ValueError("battery_pair_required")
    # Legacy flags are accepted solely to migrate old saved entries. Public
    # modes always carry their complete rules; callers cannot disable a subset.
    mode = d["target_mode"]
    if mode == "legacy":
        mode = "curve" if d["target_enabled"] else "surplus"
    if mode not in TARGET_MODES:
        raise ValueError("invalid_settings")
    d["target_mode"] = mode
    d["target_enabled"] = mode != "surplus"
    d["soc_current_enabled"] = d["target_enabled"]
    d["reserve_enabled"] = d["full_battery_enabled"] = bool(d["battery_soc_entity"])
    if d["target_enabled"] and not d["battery_soc_entity"]:
        raise ValueError("battery_pair_required")
    if d["soc_current_enabled"] and not (d["pv_entity"] or pv_entities):
        raise ValueError("pv_source_required")
    # Validate dormant settings too, so enabling a checkbox cannot revive bad input.
    Config(reserve_pct=d["reserve_pct"], reserve_restart_gap_pct=d["reserve_restart_gap_pct"])
    Config(
        full_battery_soc_pct=d["full_battery_soc_pct"], full_battery_release_gap_pct=d["full_battery_release_gap_pct"]
    )
    config(d)  # all policy bounds, including finite values
    # Keep only recognized fields: no opaque credentials or hidden settings.
    return {k: d[k] for k in (*REQUIRED, *OPTIONAL, *DEFAULTS)} | {"pv_entities": pv_entities, "grid_entities": grid_entities, "pv_night_zero_entities": night_zero} | validate_outputs(raw)


def config(d):
    return Config(
        **{
            k: d[k]
            for k in (
                "min_current_a",
                "soc_current_enabled",
                "one_phase_max_current_a",
                "three_phase_max_current_a",
                "inverter_ac_limit_w",
                "battery_discharge_limit_w",
                "pv_power_is_dc",
                "pv_conversion_efficiency",
                "target_enabled",
                "target_soc_pct",
                "target_offset_pct",
                "battery_min_soc_pct",
                "battery_max_soc_pct",
                "curve_scale",
                "battery_charge_limit_w",
                "target_max_age_s",
                "surplus_fast_tau_s",
                "surplus_slow_tau_s",
                "battery_power_is_dc",
                "battery_conversion_efficiency",
                "max_current_a",
                "margin_w",
                "start_delay_s",
                "stop_delay_s",
                "data_grace_s",
                "power_max_age_s",
                "charger_max_age_s",
                "power_max_skew_s",
                "reserve_restart_gap_pct",
                "full_battery_release_gap_pct",
                "current_change_delay_s",
            )
        },
        reserve_pct=d["reserve_pct"] if d["reserve_enabled"] else None,
        full_battery_soc_pct=d["full_battery_soc_pct"] if d["full_battery_enabled"] else None,
    )


def source_ids(d):
    # Reevaluate opt-in sleeping PV sources at sunrise and sunset.
    return tuple(
        dict.fromkeys(
            entity_id
            for entity_id in (
            [d[k]
            for k in REQUIRED + OPTIONAL
            if d[k]
            and (k not in GENERIC or d["feedback_mode"] == "entities")
            and (k not in ("pv_entity", "discharge_limit_entity") or d["soc_current_enabled"])
            and (k != "battery_target_entity" or d["target_mode"] == "curve")
            and (k != "grid_entity" or (d["grid_mode"] == "signed" and not d["grid_entities"]))
            and (k not in ("grid_import_entity", "grid_export_entity") or d["grid_mode"] == "separate")
            and (k != "pv_entity" or not d["pv_entities"])
            ] + (["sun.sun"] if d.get("pv_night_zero_entities") else []) + (d["pv_entities"] if d["soc_current_enabled"] else []) + (d["grid_entities"] if d["grid_mode"] == "signed" else [])
            )
        )
    )
