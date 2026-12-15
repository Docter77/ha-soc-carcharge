"""Time-only shortcut to the same local scheduler."""

from homeassistant.components.time import TimeEntity
from homeassistant.exceptions import HomeAssistantError

from .controls import ControlEntity
from .departure import binding


async def async_setup_entry(hass, entry, async_add_entities):
    settings = entry.runtime_data.settings
    if settings.get("control_enabled"):
        clocks = {p["id"]: DepartureTime(entry, p) for p in settings["vehicle_profiles"] if binding(hass, p)}
        entry.runtime_data.departure_clocks = clocks
        async_add_entities(list(clocks.values()))


class DepartureTime(ControlEntity, TimeEntity):
    _attr_icon = "mdi:car-clock"

    def __init__(self, entry, profile):
        self.profile_id = profile["id"]
        super().__init__(entry, "departure_" + self.profile_id, "PreCond Abfahrt setzen " + profile["name"])

    def _planner(self):
        return getattr(self.coordinator, "departures", {}).get(self.profile_id)

    @property
    def native_value(self):
        planner = self._planner()
        return planner.native_value.time() if planner and planner.native_value else None

    @property
    def extra_state_attributes(self):
        planner = self._planner()
        return {"profile_id": self.profile_id, "departure_status": planner.record.get("stage", "off") if planner else "off"}

    async def async_set_value(self, value):
        planner = self._planner()
        if not planner:
            raise HomeAssistantError("Lokale Planung nicht verfügbar.")
        await planner.set_clock(value)
