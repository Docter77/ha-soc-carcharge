from homeassistant.components.select import SelectEntity
from .controls import ControlEntity


async def async_setup_entry(hass, entry, async_add_entities):
    if hasattr(entry.runtime_data, "preference"):
        async_add_entities(
            [
                *(
                    [ControlSelect(entry, "house_target_mode", "Hausziel Quelle", {"Auto": "Auto", "Fix": "Fix"})]
                    if entry.runtime_data.settings.get("target_mode") == "curve"
                    and entry.runtime_data.settings.get("battery_target_entity")
                    else []
                ),
                ControlSelect(entry, "mode", "Lademodus", {"MAN": "MAN", "AUTO": "AUTO"}),
                ControlSelect(entry, "phase", "Phasen", {"1 PH": "1 PH", "3 PH": "3 PH", "AUTO": "AUTO"}),
                ControlSelect(entry, "wallbox_profile", "Wallboxprofil", {"11 kW": "11 kW", "22 kW": "22 kW"}),
                ControlSelect(
                    entry,
                    "vehicle",
                    "Fahrzeug",
                    {
                        "Automatisch": "auto",
                        "Ohne SOC": "none",
                        **{p["name"]: p["id"] for p in entry.runtime_data.settings["vehicle_profiles"]},
                    },
                ),
            ]
        )


class ControlSelect(ControlEntity, SelectEntity):
    def __init__(self, entry, key, name, choices):
        super().__init__(entry, key, name)
        self.choices = choices
        self._attr_options = list(choices)

    @property
    def options(self):
        if self.key == "phase" and getattr(self.coordinator, "manual_three_phase", False):
            return ["3 PH"]
        return self._attr_options

    @property
    def current_option(self):
        if self.key == "phase" and getattr(self.coordinator, "manual_three_phase", False):
            return "3 PH"
        return next((k for k, v in self.choices.items() if v == self.coordinator.prefs[self.key]), None)

    async def async_select_option(self, option):
        if option not in self.choices:
            raise ValueError("invalid_option")
        await self.coordinator.preference(self.key, self.choices[option])
