"""Display genuine input measurements without acquiring charger ownership."""

import math
from .mapping import scalar, power


def telemetry(snapshot, policy, hass=None, settings=None):
    def value(reading, maximum=1000000):
        return reading.value if reading and reading.valid(snapshot.now, policy.power_max_age_s, -maximum, maximum) else None

    ev, pv = value(snapshot.ev_power_w), value(snapshot.pv_power_w)
    discharge, export = value(snapshot.battery_discharge_w), value(snapshot.grid_export_w)
    if pv is not None and policy.pv_power_is_dc:
        pv *= policy.pv_conversion_efficiency
    if discharge is not None and policy.battery_power_is_dc:
        discharge = discharge * policy.battery_conversion_efficiency if discharge >= 0 else discharge / policy.battery_conversion_efficiency
    house = pv + (discharge or 0) - export - ev if all(x is not None for x in (pv, export, ev)) and (not snapshot.has_battery or discharge is not None) else None
    if settings and settings.get("house_entity"):
        try:
            reading = power(hass.states, settings["house_entity"], not settings["house_consumption_positive"])
            house = reading.value if reading.valid(snapshot.now, policy.power_max_age_s, 0, 1000000) else None
            if settings["house_includes_ev"] and house is not None:
                house = max(0, house - ev) if ev is not None else None
        except ValueError:
            house = None
    valid = snapshot.charger.valid(snapshot.now, policy)
    return {
        "power": ev, "pv": pv, "house": house,
        "grid": -export if export is not None else None,
        "batteryPower": -discharge if discharge is not None else None,
        "batterySoc": value(snapshot.battery_soc, 100),
        "connected": snapshot.charger.connected if valid else None,
        "allowed": snapshot.charger.allowed if valid else None,
        "phases": snapshot.charger.phases if valid else None,
        "current": snapshot.charger.current_a if valid else None,
        "feedbackValid": bool(valid), "energy": None,
    }


def vehicle_readings(hass, settings, targets, now):
    result = []
    for profile in settings["vehicle_profiles"]:
        row = hass.states.get(profile["soc_entity"])
        soc, fresh = None, False
        try:
            value = float(row.state)
            if row.attributes.get("unit_of_measurement") == "%" and math.isfinite(value) and 0 <= value <= 100:
                soc = value
            fresh = scalar(hass.states, profile["soc_entity"], now, 900, 0, 100, "%") is not None
        except (ValueError, TypeError, AttributeError):
            pass
        result.append({
            "id": profile["id"], "name": profile["name"],
            "has_soc": bool(profile["soc_entity"]), "automatic": bool(profile["identity_entity"]) and profile.get("identity_is_wallbox_specific", True),
            "plugged_state": getattr(hass.states.get(profile["identity_entity"]), "state", None),
            "soc": soc, "soc_fresh": fresh, "target": targets.get(profile["id"], 80),
            "updated_at": (row.attributes.get("timestamp") or row.last_updated.isoformat()) if row else None,
        })
    return result
