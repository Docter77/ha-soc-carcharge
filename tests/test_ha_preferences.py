import unittest
from unittest.mock import AsyncMock, patch
import test_ha_observer as base


@unittest.skipUnless(base.HAS_HA, "isolated HA required")
class HAReadOnlyPreferencesTests(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = base.HAObserverTests.asyncSetUp
    asyncTearDown = base.HAObserverTests.asyncTearDown
    seed = base.HAObserverTests.seed
    flush = base.HAObserverTests.flush
    create = base.HAObserverTests.create

    async def test_observer_preferences_restore_both_car_targets_and_no_device_commands(self):
        profiles = []
        for car in ('car_a', 'car_b'):
            self.hass.states.async_set(f'sensor.{car}_soc', 42, {'unit_of_measurement': '%'})
            profiles.append({'id': car, 'name': car, 'soc_entity': f'sensor.{car}_soc', 'identity_entity': '', 'identity_value': 'on'})
        with patch.object(type(self.hass.services), 'async_call', new_callable=AsyncMock) as call:
            entry = await self.create(vehicle_profiles=profiles)
            rt = entry.runtime_data
            for key, value in [('wallbox_profile', '22 kW'), ('vehicle', 'car_a'), ('vehicle_target', 87), ('vehicle', 'car_b'), ('vehicle_target', 95), ('phase', '1 PH'), ('current', 12), ('mode', 'MAN')]:
                await rt.preference(key, value)
            await self.hass.config_entries.async_reload(entry.entry_id)
            await self.flush()
            rt = entry.runtime_data
            self.assertEqual(rt.prefs['wallbox_profile'], '22 kW')
            self.assertEqual(rt.prefs['vehicle'], 'car_b')
            self.assertEqual(rt.prefs['vehicle_target'], 95)
            await rt.preference('vehicle', 'car_a')
            self.assertEqual(rt.prefs['vehicle_target'], 87)
            self.assertEqual(rt.data['telemetry']['power'], 4140)
            self.assertTrue(rt.data['observation_only'])
            self.assertFalse(rt.data['armed'])
            call.assert_not_awaited()

    async def test_split_grid_and_multi_pv_form_uses_all_sources(self):
        for entity, value in [('pv_a', 2000), ('pv_b', 1500), ('import', 300), ('export', 1000)]:
            self.hass.states.async_set('sensor.'+entity, value, {'unit_of_measurement': 'W'})
        entry = await self.create(grid_mode='separate', grid_import_entity='sensor.import', grid_export_entity='sensor.export', pv_entities=['sensor.pv_a', 'sensor.pv_b'], target_mode='curve', battery_power_entity='sensor.test_battery', battery_soc_entity='sensor.test_soc')
        self.assertEqual(entry.runtime_data.data['telemetry']['pv'], 3500)
        self.assertEqual(entry.runtime_data.data['telemetry']['grid'], -700)
