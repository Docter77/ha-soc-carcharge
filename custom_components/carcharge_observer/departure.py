"""One-off Mercedes departure. No charger or immediate climate commands."""

from datetime import time as clock
import re
import time

from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er

from .mapping import build_snapshot, timestamp

DOMAIN = "mbapi2020"
SERVICE = "preconditioning_configure"


def binding(hass, profile):
    """Use only the configured vehicle's own registered signals."""
    registry = er.async_get(hass)
    signal = registry.async_get(profile.get("preheat_entity", ""))
    if (not signal or signal.disabled_by or signal.platform != DOMAIN or not signal.device_id
            or not signal.config_entry_id or not profile.get("identity_entity")
            or profile.get("identity_is_wallbox_specific") is not True):
        return None
    match = re.fullmatch(r"([A-Za-z0-9]{17})_preclimatestatus", signal.unique_id)
    if not match:
        return None
    registry_id = match[1]
    sources = []
    for suffix in ("departuretimemode", "departuretime"):
        name = registry.async_get_entity_id("sensor", DOMAIN, f"{registry_id}_{suffix}")
        item = registry.async_get(name) if name else None
        if not item or item.disabled_by or item.device_id != signal.device_id or item.config_entry_id != signal.config_entry_id:
            return None
        sources.append(name)
    # Keep registry lookups case-sensitive. MBAPI2020 keys its cars by uppercase VIN.
    return registry_id.upper(), *sources


def read_plan(hass, link):
    if not link or not hass.services.has_service(DOMAIN, SERVICE):
        return "unknown", None
    _, mode_id, time_id = link
    mode = hass.states.get(mode_id)
    value = hass.states.get(time_id)

    def valid(row):
        return (row is not None and not row.attributes.get("restored")
                and row.attributes.get("retrievalstatus", "VALID") == "VALID"
                and 0 <= time.time() - timestamp(row) <= 900)

    if not valid(mode) or mode.state in ("unknown", "unavailable"):
        return "unknown", None
    if mode.state == "0":
        return "off", None
    if mode.state != "1":
        return "protected", None
    if not valid(value) or not re.fullmatch(r"(?:[01]?\d|2[0-3]):[0-5]\d(?::00)?", value.state):
        return "unknown", None
    h, m, *_ = value.state.split(":")
    return "planned", clock(int(h), int(m))


def check_plan(rt, profile_id):
    """Use the departure service directly, independently of the immediate-start button."""
    from .button import _check

    snapshot, _, _ = build_snapshot(rt.hass.states, rt.settings, rt.policy, time.time())
    status, _ = _check(rt, profile_id, snapshot.now, snapshot.charger, planning=True)
    if status != "ready":
        raise HomeAssistantError({
            "disconnected": "Keine aktuelle Anschlussbestätigung der Wallbox.",
            "active": "Klimatisierung läuft bereits.",
            "identity_stale": "Aktuelle Standortmeldung abwarten.",
            "identity_mismatch": "Fahrzeugwahl passt nicht eindeutig zum Anschluss.",
            "climate_stale": "Aktuelle Klimarückmeldung von Mercedes abwarten.",
            "uncertain": "Standort, Fahrzeugwahl oder Klimarückmeldung derzeit nicht eindeutig.",
        }.get(status, "Keine Klimafunktion eingerichtet."))
    profile = next(p for p in rt.settings["vehicle_profiles"] if p["id"] == profile_id)
    link = binding(rt.hass, profile)
    mode, _ = read_plan(rt.hass, link)
    if not link or mode not in ("off", "planned"):
        raise HomeAssistantError("Fahrzeugplan geschützt oder Abfahrtsmodus unbekannt.")
    return link, mode


async def request(rt, profile_id, value, context, *, expected_link=None, require_off=False):
    if rt.lock.locked() or getattr(rt, "climate_busy", False) or time.monotonic() < getattr(rt, "climate_until", 0):
        raise HomeAssistantError("Bitte die Klimarückmeldung abwarten.")
    link, mode = check_plan(rt, profile_id)
    if (expected_link and link != expected_link) or (require_off and mode != "off"):
        raise HomeAssistantError("Fahrzeug oder Plan hat sich geändert.")
    if value is None and mode != "planned":
        raise HomeAssistantError("Keine bestätigte Einzelabfahrt zum Löschen.")
    if value is not None and (value.second or value.microsecond or value.tzinfo):
        raise HomeAssistantError("Abfahrtszeit in ganzen Minuten angeben.")
    data = {"vin": link[0], "departure_time_mode": int(value is not None)}
    if value is not None:
        data["departure_time"] = value.hour * 60 + value.minute
    rt.climate_busy = True
    rt.climate_until = time.monotonic() + 15
    try:
        await rt.hass.services.async_call(DOMAIN, SERVICE, data, blocking=True, context=context)
    finally:
        rt.climate_busy = False
