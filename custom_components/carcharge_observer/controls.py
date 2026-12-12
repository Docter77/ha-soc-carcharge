"""Native HA control entities; generic entity services provide permission checks."""

from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.helpers.entity import DeviceInfo
from .settings import DOMAIN


class ControlEntity(CoordinatorEntity):
    _attr_has_entity_name = True

    def __init__(self, entry, key, name):
        super().__init__(entry.runtime_data)
        self.key = key
        self._attr_unique_id = f"{entry.entry_id}_control_{key}"
        self._attr_name = name
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)}, name="SCC", manufacturer="SCC",
            model="Configured control" if entry.runtime_data.settings.get("control_enabled") else "Read-only observation"
        )
