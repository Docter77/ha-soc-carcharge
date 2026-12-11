from homeassistant.components.number import NumberEntity, NumberMode
from .controls import ControlEntity


async def async_setup_entry(hass, entry, async_add_entities):
    if entry.runtime_data.settings.get("control_enabled"):
        async_add_entities(
            ControlNumber(entry, *spec)
            for spec in (
                ("current", "Strom", 6, entry.runtime_data.settings["max_current_a"], 1, "A"),
                ("vehicle_target", "Auto Ziel-SOC", 10, 100, 10, "%"),
                ("house_target", "Haus Ziel-SOC", 20, 90, 1, "%"),
                ("reserve", "Haus Reserve", 0, 85, 1, "%"),
            )
        )


class ControlNumber(ControlEntity, NumberEntity):
    _attr_mode = NumberMode.BOX

    def __init__(self, entry, key, name, low, high, step, unit):
        super().__init__(entry, key, name)
        self._attr_native_min_value, self._attr_native_max_value = low, high
        self._attr_native_step, self._attr_native_unit_of_measurement = step, unit

    @property
    def native_value(self):
        return self.coordinator.prefs[self.key]

    async def async_set_native_value(self, value):
        await self.coordinator.preference(self.key, value)
