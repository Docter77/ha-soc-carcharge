from homeassistant.components.switch import SwitchEntity
from .controls import ControlEntity


async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities(ControlSwitch(entry, key, name) for key, name in (
        ("preheat_grid", "PreCond aus dem Netz erlauben"),
        ("battery_use", "MAN Batterie nutzen"),
        ("sun_mode_switch", "Sonnenaufgang AUTO Sonnenuntergang MAN"),
    ))


class ControlSwitch(ControlEntity, SwitchEntity):
    @property
    def is_on(self):
        return self.coordinator.prefs[self.key]

    async def async_turn_on(self, **kwargs):
        await self.coordinator.preference(self.key, True)

    async def async_turn_off(self, **kwargs):
        await self.coordinator.preference(self.key, False)
