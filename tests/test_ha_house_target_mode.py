"""Verify target selection across live and observing entries, without a charger."""

import unittest
from unittest.mock import AsyncMock, patch

import test_ha_control as ctl
from test_ha_observer import HAS_HA
from carcharge_core.preferences import load_preferences, updated_preferences


class TargetModeTests(unittest.TestCase):
    def test_existing_preferences(self):
        params = dict(max_current_a=16, target_soc_pct=70, reserve_pct=30, vehicle_profiles=[])
        old, cars = load_preferences(params, {"prefs": {"house_target": 73}})
        self.assertEqual(old["house_target_mode"], "Auto")
        new, _ = updated_preferences(params, old, cars, "house_target_mode", "Fix")
        self.assertEqual(load_preferences(params, {"prefs": new})[0], new)
        self.assertEqual(new["house_target"], 73)
        with self.assertRaises(ValueError):
            updated_preferences(params, new, cars, "house_target_mode", "bad")


@unittest.skipUnless(HAS_HA, "isolated HA required")
class NativeTargetTests(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = ctl.HAControlTests.asyncSetUp
    asyncTearDown = ctl.HAControlTests.asyncTearDown
    seed = ctl.HAControlTests.seed
    create = ctl.HAControlTests.create
    flush = ctl.HAControlTests.flush
    feedback = ctl.HAControlTests.feedback
    outputs = ctl.HAControlTests.outputs

    async def verify_mode(self, live):
        from homeassistant.helpers import entity_registry
        self.hass.states.async_set("sensor.test_goal", "52", {"unit_of_measurement": "%"})
        self.hass.states.async_set("sensor.test_soc", "65", {"unit_of_measurement": "%"})
        self.hass.states.async_set("sensor.test_battery", "100", {"unit_of_measurement": "W"})
        self.hass.states.async_set("sensor.test_pv", "3200", {"unit_of_measurement": "W"})
        with patch.object(type(self.hass.services), "async_call", new_callable=AsyncMock) as calls:
            entry = await self.create(target_mode="curve", pv_entities=["sensor.test_pv"],
                                      battery_power_entity="sensor.test_battery",
                                      battery_soc_entity="sensor.test_soc",
                                      battery_target_entity="sensor.test_goal",
                                      **(self.outputs() if live else {}))
            rt = entry.runtime_data
            await self.flush()
            selector = entity_registry.async_get(self.hass).async_get_entity_id(
                "select", "carcharge_observer", entry.entry_id + "_control_house_target_mode")
            self.assertEqual(self.hass.states.get(selector).state, "Auto")
            self.assertEqual(rt.data["target_input_pct"], 52)
            await rt.preference("house_target", 75)
            await self.flush()
            self.assertEqual(rt.data["target_input_pct"], 52)
            await rt.preference("house_target_mode", "Fix")
            await self.flush()
            self.assertEqual(rt.data["target_input_pct"], 75)
            self.assertFalse(rt.data["external_target"])
            self.assertIsNotNone(rt.data["pv_on_w"])
            self.assertIsNotNone(rt.data["pv_off_w"])
            await self.hass.config_entries.async_reload(entry.entry_id)
            await self.flush()
            rt = entry.runtime_data
            self.assertEqual(rt.data["target_input_pct"], 75)
            self.hass.states.async_set("sensor.test_goal", "unavailable")
            await self.flush()
            self.assertEqual(rt.data["target_input_pct"], 75)
            await rt.preference("house_target_mode", "Auto")
            await self.flush()
            self.assertIsNone(rt.data["target_input_pct"])
            self.assertFalse(rt.data["armed"])
            calls.assert_not_awaited()

    async def test_observer(self):
        await self.verify_mode(False)

    async def test_live(self):
        await self.verify_mode(True)
