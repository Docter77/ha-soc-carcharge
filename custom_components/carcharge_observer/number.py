from homeassistant.components.number import NumberEntity, NumberMode
from .controls import ControlEntity
from .core.preferences import current_limit


async def async_setup_entry(hass, entry, async_add_entities):
    if hasattr(entry.runtime_data, "preference"):
        async_add_entities(
            ControlNumber(entry, *spec)
            for spec in (
                ("current", "Strom", entry.runtime_data.settings["min_current_a"], entry.runtime_data.settings["max_current_a"], 1, "A"),
                ("vehicle_target", "Auto Ziel-SOC", 10, 100, 1, "%"),
                ("house_target", "Haus Ziel-SOC", 20, 90, 1, "%"),
                ("reserve", "Haus Reserve", 0, 85, 1, "%"),
                ("battery_soc_limit", "MAN Batterie SOC-Untergrenze", 0, 95, 1, "%"),
                ("current_delay", "Strom Wartezeit", 0, 300, 1, "s"),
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
        if self.key == "vehicle_target" and self.coordinator.data:
            return self.coordinator.data.get("prefs", {}).get(self.key, self.coordinator.prefs[self.key])
        return self.coordinator.prefs[self.key]

    @property
    def native_max_value(self):
        return current_limit(self.coordinator.settings, self.coordinator.prefs) if self.key == "current" else self._attr_native_max_value

    async def async_set_native_value(self, value):
        await self.coordinator.preference(self.key, value)
