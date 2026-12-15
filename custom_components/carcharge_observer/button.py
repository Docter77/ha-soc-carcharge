"""One explicit climate request, permanently bound to one vehicle profile."""

import time

from homeassistant.components.button import ButtonEntity
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er

from .controls import ControlEntity
from .departure import binding, request
from .mapping import build_snapshot, state, timestamp


async def async_setup_entry(hass, entry, async_add_entities):
    settings = entry.runtime_data.settings
    if settings.get("control_enabled"):
        controls = [ControlButton(entry, k, n) for k, n in (("start", "Start"), ("stop", "Stop"))]
        controls.extend(ClimateButton(entry, p) for p in settings["vehicle_profiles"]
                        if p.get("preheat_entity") and p.get("identity_entity") and p.get("identity_is_wallbox_specific") is True)
        controls.extend(ClimateButton(entry, p, stop=True) for p in settings["vehicle_profiles"]
                        if p.get("preheat_entity") and p.get("identity_entity")
                        and p.get("identity_is_wallbox_specific") is True
                        and _target(hass, p, stop=True, registry_only=True))
        controls.extend(ClimateSupply(entry, p) for p in settings["vehicle_profiles"]
                        if p.get("preheat_entity") and p.get("identity_entity")
                        and p.get("identity_is_wallbox_specific") is True)
        controls.extend(CancelDeparture(entry, p) for p in settings["vehicle_profiles"] if binding(hass, p))
        async_add_entities(controls)


class ControlButton(ControlEntity, ButtonEntity):
    @property
    def available(self):
        return self.key == "stop" or super().available

    async def async_press(self):
        await self.coordinator.command(self.key)


def _target(hass, profile, *, stop=False, registry_only=False):
    """Match the exact device and config entry. Never derive names from license plates."""
    registry = er.async_get(hass)
    signal = registry.async_get(profile["preheat_entity"])
    configured = profile.get("preheat_button")
    if not signal or not signal.device_id or signal.disabled_by or not signal.config_entry_id:
        return None
    if signal.platform == "mbapi2020" and signal.unique_id.endswith("_preclimatestatus"):
        suffix = "_btn_preheat_stop_now" if stop else "_btn_preheat_start_now"
        uid = signal.unique_id.removesuffix("_preclimatestatus") + suffix
        name = registry.async_get_entity_id("button", signal.platform, uid)
        if not stop and configured and configured != name:
            return None
    else:
        name = None if stop else configured
    target = registry.async_get(name) if name else None
    if (not target or target.disabled_by or target.platform == "carcharge_observer"
            or target.device_id != signal.device_id or target.config_entry_id != signal.config_entry_id
            or target.platform != signal.platform or not name.startswith("button.")):
        return None
    # The registry is available before the Mercedes entities publish their first states.
    if registry_only:
        return name
    row = hass.states.get(name)
    # A button that has never been pressed legitimately has state unknown.
    if row and row.state != "unavailable" and not row.attributes.get("restored"):
        return name
    return None


def _check(rt, profile_id, now, charger, *, stop=False, planning=False):
    if (not rt.settings.get("control_enabled") or rt.closed or not rt.preferences_loaded
            or not charger or not charger.valid(now, rt.policy) or charger.error or charger.connected is not True):
        return "disconnected", None
    try:
        matched = []
        for p in rt.settings["vehicle_profiles"]:
            if not p.get("identity_entity") or p.get("identity_is_wallbox_specific") is not True:
                continue
            identity = state(rt.hass.states, p["identity_entity"])
            if not 0 <= now - timestamp(identity) <= 120:
                return ("identity_stale" if planning else "uncertain"), None
            if identity.state == p["identity_value"]:
                matched.append(p)
        if len(matched) != 1 or matched[0]["id"] != profile_id or rt.identify().profile_id != profile_id:
            return ("identity_mismatch" if planning else "uncertain"), None
        profile = matched[0]
        if not profile.get("preheat_entity"):
            return "unsupported", None
        climate = state(rt.hass.states, profile["preheat_entity"])
        # The one-off planner checks the car's schedule independently. It never
        # issues an immediate climate start or a wallbox command.
        age_limit = 900 if planning and climate.attributes.get("retrievalstatus") == "VALID" else 120
        if not 0 <= now - timestamp(climate) <= age_limit:
            return ("climate_stale" if planning else "uncertain"), None
        if planning and climate.attributes.get("retrievalstatus", "VALID") != "VALID":
            return "climate_stale", None
        if climate.state == profile.get("preheat_value", "on"):
            if stop:
                target = _target(rt.hass, profile, stop=True)
                return ("active", target) if target else ("unsupported", None)
            return "active", None
        if climate.state != "off" or profile.get("preheat_value", "on") != "on":
            return "uncertain", None
        if planning:
            return "ready", None
        if stop:
            return "idle", None
        target = _target(rt.hass, profile)
        return ("ready", target) if target else ("unsupported", None)
    except (ValueError, KeyError):
        return "uncertain", None


class ClimateSupply(ControlEntity, ButtonEntity):
    """Explicitly request minimum power for an already active climate cycle."""

    def __init__(self, entry, profile):
        self.profile_id = profile["id"]
        super().__init__(entry, "supply_" + self.profile_id, "PreCond Netzfreigabe " + profile["name"])

    async def async_press(self):
        rt = self.coordinator
        async with rt.lock:
            s, _ = rt.snapshot()
            status, _ = _check(rt, self.profile_id, s.now, s.charger)
            if (status != "active" or not rt.prefs.get("preheat_grid") or rt.preheat.active
                    or (rt.gate.owned and (not rt.gate.armed or rt.gate.pending))
                    or rt.recovery_journal or s.charger.allowed
                    or self.profile_id in rt.preheat.blocked):
                raise HomeAssistantError("Keine bestätigte, freigegebene Klimasitzung.")
            if not await rt.preheat.update(s, requested=self.profile_id):
                raise HomeAssistantError("Netzfreigabe nicht möglich.")
            saved = rt.preheat.saved
            if (saved.get("active") and saved.get("vehicle") == self.profile_id
                    and isinstance(saved.get("since"), (float, int))):
                rt.preheat.since = min(rt.preheat.since, saved["since"])
                await rt.save()
        rt.schedule()


class ClimateButton(ControlEntity, ButtonEntity):
    _attr_icon = "mdi:car-defrost-front"

    def __init__(self, entry, profile, *, stop=False):
        self.profile_id = profile["id"]
        self.deadline = 0
        self.sending = False
        self.stop_climate = stop
        self.required_status = "active" if stop else "ready"
        if stop:
            self._attr_icon = "mdi:fan-off"
            super().__init__(entry, "stop_climate_" + self.profile_id, "PreCond stoppen " + profile["name"])
        else:
            super().__init__(entry, "climate_" + self.profile_id, "PreCond starten " + profile["name"])

    @property
    def extra_state_attributes(self):
        rt = self.coordinator
        snapshot = getattr(rt, "last_snapshot", None)
        status, _ = _check(rt, self.profile_id, time.time(), snapshot.charger if snapshot else None,
                           stop=self.stop_climate)
        if status == self.required_status and (self.sending or time.monotonic() < self.deadline):
            status = "waiting"
        return {"climate_status": status, "profile_id": self.profile_id}

    async def async_press(self):
        rt = self.coordinator
        # Avoid queueing a vehicle command behind a wallbox operation.
        if (self.sending or time.monotonic() < self.deadline or rt.lock.locked()
                or getattr(rt, "climate_busy", False)
                or (not self.stop_climate and time.monotonic() < getattr(rt, "climate_until", 0))):
            raise HomeAssistantError("PreCond ist beschäftigt. Bitte Rückmeldung abwarten.")
        now = time.time()
        snapshot, _, _ = build_snapshot(rt.hass.states, rt.settings, rt.policy, now)
        status, target = _check(rt, self.profile_id, now, snapshot.charger, stop=self.stop_climate)
        if status != self.required_status or not target:
            raise HomeAssistantError("PreCond gesperrt. Anschluss, Fahrzeug und Klimastatus prüfen.")
        self.sending = True
        rt.climate_busy = True
        rt.climate_until = time.monotonic() + 15
        self.deadline = time.monotonic() + (15 if self.stop_climate else 120)
        self.async_write_ha_state()
        try:
            await rt.hass.services.async_call(
                "button", "press", {"entity_id": target}, blocking=True, context=self._context
            )
        except Exception:
            if self.stop_climate:
                self.deadline = 0
            raise
        finally:
            self.sending = False
            rt.climate_busy = False
            self.async_write_ha_state()


class CancelDeparture(ControlEntity, ButtonEntity):
    _attr_icon = "mdi:calendar-remove"

    def __init__(self, entry, profile):
        self.profile_id = profile["id"]
        super().__init__(entry, "cancel_departure_" + self.profile_id, "PreCond Abfahrt löschen " + profile["name"])

    @property
    def extra_state_attributes(self):
        return {"profile_id": self.profile_id}

    async def async_press(self):
        planner = getattr(self.coordinator, "departures", {}).get(self.profile_id)
        if planner:
            await planner.cancel_plan(self._context)
        else:
            await request(self.coordinator, self.profile_id, None, self._context)
