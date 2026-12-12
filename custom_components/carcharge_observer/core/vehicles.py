"""Vehicle identity resolution; never mix SOCs or silently select another car."""

import re
from dataclasses import dataclass


def profiles(raw):
    if not isinstance(raw, list) or len(raw) > 12:
        raise ValueError("invalid_vehicle_profiles")
    result = []
    for p in raw:
        required = {"id", "name", "soc_entity", "identity_entity", "identity_value"}
        if (
            not isinstance(p, dict)
            or not required <= set(p)
            or set(p) - required - {"identity_is_wallbox_specific", "preheat_entity", "preheat_button", "preheat_value", "auto_takeover"}
        ):
            raise ValueError("invalid_vehicle_profile")
        if "identity_is_wallbox_specific" in p and type(p["identity_is_wallbox_specific"]) is not bool:
            raise ValueError("invalid_vehicle_identity")
        if "auto_takeover" in p and type(p["auto_takeover"]) is not bool:
            raise ValueError("invalid_vehicle_identity")
        if not isinstance(p["id"], str) or p["id"] in ("auto", "none") or not re.fullmatch(r"[a-z0-9_]{1,40}", p["id"]):
            raise ValueError("invalid_vehicle_id")
        if (
            not isinstance(p["name"], str)
            or not 1 <= len(p["name"].strip()) <= 60
            or p["name"] in ("Automatisch", "Ohne SOC")
        ):
            raise ValueError("invalid_vehicle_name")
        for k, domains in (
            ("soc_entity", "sensor|number"),
            ("identity_entity", "sensor|binary_sensor|switch|input_boolean"),
        ):
            if not isinstance(p[k], str) or p[k] and not re.fullmatch(r"(?:" + domains + r")\.[a-z0-9_]+", p[k]):
                raise ValueError("invalid_vehicle_source")
        if not isinstance(p["identity_value"], str) or not p["identity_value"] or len(p["identity_value"]) > 80:
            raise ValueError("invalid_vehicle_identity")
        entity = p.get("preheat_entity", "")
        value = p.get("preheat_value", "on")
        if (
            not isinstance(entity, str)
            or entity
            and not re.fullmatch(r"(?:sensor|binary_sensor|switch|input_boolean)\.[a-z0-9_]+", entity)
            or not isinstance(value, str)
            or not value
            or len(value) > 80
        ):
            raise ValueError("invalid_vehicle_preheat")
        button = p.get("preheat_button", "")
        if not isinstance(button, str) or button and (
            not re.fullmatch(r"button\.[a-z0-9_]+", button)
            or not entity or not p["identity_entity"] or p.get("identity_is_wallbox_specific") is not True
            or value != "on" or any(row.get("preheat_button") == button for row in result)
        ):
            raise ValueError("invalid_vehicle_preheat")
        result.append(dict(p))
    if len({p["id"] for p in result}) != len(result) or len({p["name"].strip().casefold() for p in result}) != len(
        result
    ):
        raise ValueError("duplicate_vehicle")
    return result


@dataclass(frozen=True)
class Identity:
    profile_id: str | None
    manual: bool = False


def resolve(profile_list, selection, detected, *, locked=None):
    known = {p["id"] for p in profile_list}
    active = set(detected)
    if not active <= known or len(active) > 1:
        raise ValueError("vehicle_identity_ambiguous")
    if locked:
        if locked.profile_id is None:
            return locked  # Explicit no-SOC session never borrows a detected car's SOC.
        if active and active != {locked.profile_id}:
            raise ValueError("vehicle_identity_conflict")
        if not locked.manual and active != {locked.profile_id}:
            raise ValueError("vehicle_identity_missing")
        return locked
    if selection == "none":
        return Identity(None, True)
    if selection == "auto":
        if len(active) != 1:
            raise ValueError("vehicle_identity_missing")
        return Identity(next(iter(active)), False)
    if selection not in known:
        raise ValueError("unknown_vehicle")
    if active and active != {selection}:
        raise ValueError("vehicle_identity_conflict")
    # Explicit selection is the user's confirmation of the connected vehicle.
    return Identity(selection, True)
