"""Diagnostic sensors shared by observation and opt-in control."""

from homeassistant.components.sensor import SensorEntity
from dataclasses import asdict
from homeassistant.helpers.entity import DeviceInfo, EntityCategory
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from .settings import DOMAIN, VERSION, REQUIRED, OPTIONAL

SENSORS = {
    "action": None,
    "reason": None,
    "proposed_current": "A",
    "actual_current": "A",
    "available_power": "W",
    "comparison": None,
}


async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities(ObserverSensor(entry, key, unit) for key, unit in SENSORS.items())


class ObserverSensor(CoordinatorEntity, SensorEntity):
    _attr_has_entity_name = True
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, entry, key, unit):
        super().__init__(entry.runtime_data)
        self.key = key
        self._attr_unique_id = f"{entry.entry_id}_{key}"
        self._attr_translation_key = key
        self._attr_native_unit_of_measurement = unit
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name="SCC",
            manufacturer="SCC",
            model="Configured control" if self.coordinator.settings.get("control_enabled") else "Read-only observation",
        )

    @property
    def native_value(self):
        return self.coordinator.data.get(self.key) if self.coordinator.data else None

    @property
    def extra_state_attributes(self):
        if self.key == "reason":
            data = self.coordinator.data or {}
            cfg = self.coordinator.settings
            # The optional blueprint must never address another output or an observer.
            selector = cfg.get("allow_output", "")
            can_lock = (
                cfg.get("control_enabled") and cfg.get("exclusive_control_confirmed")
                and cfg.get("feedback_mode") == "goe" and selector.startswith("select.")
                and cfg.get("allow_off") == "1" and cfg.get("allow_on") == "2"
            )
            return {
                "goe_stop_selector": selector if can_lock else None,
                "observation_only": not self.coordinator.settings.get("control_enabled", False),
                "observer_version": VERSION,
                "feedback_mode": self.coordinator.settings["feedback_mode"],
                "source_issues": data.get("issues", []),
                "control_status": data,
                "policy": asdict(self.coordinator.policy),
                "pv_night_zero_entities": self.coordinator.settings.get("pv_night_zero_entities", []),
                "sources": {k: self.coordinator.settings[k] for k in REQUIRED + OPTIONAL} | {"pv_entities": self.coordinator.settings["pv_entities"], "grid_entities": self.coordinator.settings["grid_entities"]},
                "grid_import_positive": self.coordinator.settings["grid_import_positive"],
                "battery_charge_positive": self.coordinator.settings["battery_charge_positive"],
                "pv_command": data.get("pv_command", "—"),
                **{
                    k: data.get(k)
                    for k in (
                        "current_stage_start_pct",
                        "current_stage_mid_pct",
                        "current_stage_full_pct",
                        "physical_budget_w",
                        "surplus_raw_w",
                        "surplus_fast_w",
                        "surplus_slow_w",
                        "pv_on_w",
                        "pv_off_w",
                        "effective_target_pct",
                        "target_input_pct",
                        "full_battery_active",
                        "reserve_blocked",
                        "current_target_pending",
                        "next_check_at",
                        "data_held",
                    )
                },
            }
        return {"observation_only": not self.coordinator.settings.get("control_enabled", False)}
