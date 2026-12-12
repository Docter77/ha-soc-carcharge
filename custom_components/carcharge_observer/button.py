from homeassistant.components.button import ButtonEntity
from .controls import ControlEntity


async def async_setup_entry(hass, entry, async_add_entities):
    if entry.runtime_data.settings.get("control_enabled"):
        async_add_entities(ControlButton(entry, k, n) for k, n in (("start", "Start"), ("stop", "Stop")))


class ControlButton(ControlEntity, ButtonEntity):
    @property
    def available(self):
        return self.key == "stop" or super().available

    async def async_press(self):
        await self.coordinator.command(self.key)
