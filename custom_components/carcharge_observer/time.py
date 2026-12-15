"""Explicit per-vehicle departure request with vehicle-sourced readback."""

from homeassistant.components.time import TimeEntity
from homeassistant.helpers.event import async_track_state_change_event

from .controls import ControlEntity
from .departure import binding, read_plan, request


async def async_setup_entry(hass, entry, async_add_entities):
    settings = entry.runtime_data.settings
    if settings.get("control_enabled"):
        async_add_entities(DepartureTime(entry, p) for p in settings["vehicle_profiles"] if binding(hass, p))


class DepartureTime(ControlEntity, TimeEntity):
    _attr_icon = "mdi:car-clock"

    def __init__(self, entry, profile):
        self.profile_id = profile["id"]
        super().__init__(entry, "departure_" + self.profile_id, "PreCond Abfahrt setzen " + profile["name"])

    def _binding(self):
        profile = next(p for p in self.coordinator.settings["vehicle_profiles"] if p["id"] == self.profile_id)
        return binding(self.hass, profile)

    async def async_added_to_hass(self):
        await super().async_added_to_hass()
        link = self._binding()
        if link:
            self.async_on_remove(async_track_state_change_event(self.hass, list(link[1:]), self._changed))

    async def _changed(self, event):
        self.async_write_ha_state()

    @property
    def native_value(self):
        return read_plan(self.hass, self._binding())[1]

    @property
    def extra_state_attributes(self):
        return {"profile_id": self.profile_id, "departure_status": read_plan(self.hass, self._binding())[0]}

    async def async_set_value(self, value):
        planner = getattr(self.coordinator, "departures", {}).get(self.profile_id)
        if planner:
            await planner.set_clock(value, self._context)
        else:
            await request(self.coordinator, self.profile_id, value, self._context)
