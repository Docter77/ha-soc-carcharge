"""Validated, portable preferences; no device commands or automatic starts."""

import math

PREFS = {
    "mode": "MAN", "phase": "AUTO", "current": 6,
    "house_target_mode": "Auto", "vehicle_target": 80, "house_target": 70, "reserve": 30,
    "vehicle": "auto", "wallbox_profile": "11 kW",
    "manual_three_phase": False, "battery_use": False, "battery_soc_limit": 30, "sun_mode_switch": False, "preheat_grid": False,
    "current_delay": 30,
}
PROFILES = {"11 kW": 16, "22 kW": 32}


def current_limit(settings, prefs):
    return min(settings["max_current_a"], PROFILES[prefs["wallbox_profile"]])


def validate_preference(settings, prefs, key, value):
    if key in ("manual_three_phase", "battery_use", "sun_mode_switch", "preheat_grid"):
        if type(value) is not bool:
            raise ValueError("invalid_preference")
        return
    choices = {
        "house_target_mode": {"Auto", "Fix"},
        "mode": {"MAN", "AUTO"}, "phase": {"1 PH", "3 PH", "AUTO"},
        "wallbox_profile": set(PROFILES),
        "vehicle": {"auto", "none"} | {p["id"] for p in settings["vehicle_profiles"]},
    }
    if key in choices:
        if not isinstance(value, str) or value not in choices[key]:
            raise ValueError("invalid_preference")
        return
    ranges = {
        "current": (settings.get("min_current_a", 6), current_limit(settings, prefs)), "vehicle_target": (10, 100),
        "house_target": (20, 90), "reserve": (0, 85),
        "battery_soc_limit": (0, 95),
        "current_delay": (0, 300),
    }
    if (key not in ranges or type(value) not in (int, float)
            or not math.isfinite(value) or value != int(value)
            or not ranges[key][0] <= value <= ranges[key][1]):
        raise ValueError("invalid_preference")


def load_preferences(settings, saved, *, default_mode="MAN"):
    saved = saved if isinstance(saved, dict) else {}
    prefs = PREFS | {
        "mode": default_mode,
        "current_delay": settings.get("current_change_delay_s", 30),
        "house_target": settings["target_soc_pct"], "reserve": settings["reserve_pct"],
        "wallbox_profile": "22 kW" if settings["max_current_a"] > 16 else "11 kW",
        "current": settings["max_current_a"] if default_mode == "AUTO" else settings.get("min_current_a", 6),
    }
    if not settings["vehicle_profiles"]:
        prefs["vehicle"] = "none"
    raw = saved.get("prefs", {})
    raw = raw if isinstance(raw, dict) else {}
    # Restore the profile before validating a current up to 32 A.
    for key in ("wallbox_profile", *[k for k in PREFS if k != "wallbox_profile"]):
        if key in raw:
            try:
                validate_preference(settings, prefs, key, raw[key])
                prefs[key] = raw[key]
            except ValueError:
                pass
    if prefs["reserve"] > prefs["house_target"] - 5:
        prefs["reserve"] = max(0, prefs["house_target"] - 5)
    targets = {}
    raw_targets = saved.get("vehicle_targets", {})
    for profile in settings["vehicle_profiles"]:
        target = raw_targets.get(profile["id"], prefs["vehicle_target"]) if isinstance(raw_targets, dict) else prefs["vehicle_target"]
        try:
            validate_preference(settings, prefs, "vehicle_target", target)
            targets[profile["id"]] = target
        except ValueError:
            targets[profile["id"]] = PREFS["vehicle_target"]
    prefs["vehicle_target"] = targets.get(prefs["vehicle"], prefs["vehicle_target"])
    return prefs, targets


def updated_preferences(settings, prefs, targets, key, value):
    validate_preference(settings, prefs, key, value)
    candidate, new_targets = dict(prefs), dict(targets)
    candidate[key] = value
    if key == "vehicle":
        candidate["vehicle_target"] = new_targets.get(value, PREFS["vehicle_target"])
    if key == "vehicle_target" and candidate["vehicle"] in new_targets:
        new_targets[candidate["vehicle"]] = value
    if key == "wallbox_profile":
        candidate["current"] = min(candidate["current"], current_limit(settings, candidate))
    if candidate["reserve"] > candidate["house_target"] - 5:
        raise ValueError("reserve_below_target_required")
    return candidate, new_targets
