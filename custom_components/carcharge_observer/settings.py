"""Validated source configuration, free of installation-specific identifiers."""

import re
from .core.policy import Config
from .outputs import validate_outputs

DOMAIN = "carcharge_observer"
VERSION = "0.0.8b1"
REQUIRED = ("feedback_entity", "grid_entity", "cable_entity", "hardware_entity")
GENERIC = (
    "connected_entity",
    "allowed_entity",
    "fault_entity",
    "current_entity",
    "phases_entity",
    "voltage_entity",
)
BOOLEAN_SOURCES = ("connected_entity", "allowed_entity", "fault_entity")
FEEDBACK_MODES = ("goe", "entities")
OPTIONAL = (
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
    if d["feedback_mode"] not in FEEDBACK_MODES:
        raise ValueError("invalid_settings")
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
    if d["soc_current_enabled"] and not d["pv_entity"]:
        raise ValueError("pv_source_required")
    # Validate dormant settings too, so enabling a checkbox cannot revive bad input.
    Config(reserve_pct=d["reserve_pct"], reserve_restart_gap_pct=d["reserve_restart_gap_pct"])
    Config(
        full_battery_soc_pct=d["full_battery_soc_pct"], full_battery_release_gap_pct=d["full_battery_release_gap_pct"]
    )
    config(d)  # all policy bounds, including finite values
    # Keep only recognized fields: no opaque credentials or hidden settings.
    return {k: d[k] for k in (*REQUIRED, *OPTIONAL, *DEFAULTS)} | validate_outputs(raw)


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
    # PV production is informational; it does not schedule policy evaluations.
    return tuple(
        dict.fromkeys(
            d[k]
            for k in REQUIRED + OPTIONAL
            if d[k]
            and (k not in GENERIC or d["feedback_mode"] == "entities")
            and (k not in ("pv_entity", "discharge_limit_entity") or d["soc_current_enabled"])
            and (k != "battery_target_entity" or d["target_mode"] == "curve")
        )
    )
