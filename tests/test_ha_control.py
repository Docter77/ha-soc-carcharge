import time
import unittest
from unittest.mock import AsyncMock, patch
import test_ha_observer as base
from test_ha_observer import HAS_HA, settings, payload


@unittest.skipUnless(HAS_HA, "isolated HA required")
class HAControlTests(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = base.HAObserverTests.asyncSetUp
    asyncTearDown = base.HAObserverTests.asyncTearDown
    seed = base.HAObserverTests.seed
    flush = base.HAObserverTests.flush
    create = base.HAObserverTests.create

    async def test_native_sun_callbacks_select_modes_without_start(self):
        with patch('homeassistant.helpers.event.async_track_sunrise', return_value=lambda: None) as rise, patch('homeassistant.helpers.event.async_track_sunset', return_value=lambda: None) as setting:
            entry = await self.create(**self.outputs())
            await entry.runtime_data.preference('sun_mode_switch', True)
            await rise.call_args.args[1]()
            self.assertEqual(entry.runtime_data.prefs['mode'], 'AUTO')
            await setting.call_args.args[1]()
            self.assertEqual(entry.runtime_data.prefs['mode'], 'MAN')
            self.assertFalse(entry.runtime_data.gate.armed)

    async def test_metrics_update_in_man_and_external_charge_without_commands(self):
        opts = self.outputs() | dict(target_mode="curve", pv_entities=["sensor.test_pv"], battery_power_entity="sensor.test_battery", battery_soc_entity="sensor.test_soc")
        with patch.object(type(self.hass.services), "async_call", new_callable=AsyncMock) as call:
            entry = await self.create(**opts)
            rt = entry.runtime_data
            self.assertIsNotNone(rt.data["surplus_fast_w"])
            self.assertIsNotNone(rt.data["pv_on_w"])
            self.feedback(alw=True, nrg=[230, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 1380])
            await self.flush()
            self.assertEqual(rt.data["reason"], "running_charge_not_owned")
            self.assertIsNotNone(rt.data["surplus_slow_w"])
            self.assertFalse(rt.gate.owned)
            call.assert_not_awaited()

    async def test_sunrise_defers_switch_until_running_man_session_ends(self):
        entry=await self.create(**self.outputs())
        rt=entry.runtime_data
        with patch.object(type(self.hass.services),"async_call",new_callable=AsyncMock) as call:
            await rt.command('start')
            self.feedback(alw=True,nrg=[230,0,0,0,0,0,0,0,0,0,0,1380])
            await self.flush()
            call.reset_mock()
            await rt.sun_mode('AUTO')
            await self.flush()
            self.assertEqual(rt.prefs['mode'],'MAN')
            self.assertEqual(rt.pending_sun_mode,'AUTO')
            self.assertTrue(rt.gate.armed)
            call.assert_not_awaited()
            await rt.command('stop')
            self.feedback()
            await self.flush()
            self.assertFalse(rt.gate.armed)
            self.assertEqual(rt.prefs['mode'],'AUTO')
            self.assertIsNone(rt.pending_sun_mode)

    async def test_auto_vehicle_display_target_updates_and_fallback_stays_without_soc(self):
        opts = self.outputs()
        profiles = []
        for ident, soc in [("family_a", 42), ("family_b", 93), ("fallback", None)]:
            if soc is not None:
                self.hass.states.async_set("sensor."+ident+"_soc", soc, {"unit_of_measurement":"%"})
            self.hass.states.async_set("binary_sensor."+ident+"_at_site", "on" if ident == "family_a" else "off")
            profiles.append({"id":ident,"name":ident,"soc_entity":"sensor."+ident+"_soc" if soc is not None else "", "identity_entity":"binary_sensor."+ident+"_at_site", "identity_value":"on", "identity_is_wallbox_specific":True})
        opts["vehicle_profiles"] = profiles
        entry = await self.create(**opts)
        rt = entry.runtime_data
        self.assertEqual(rt.data["vehicle_id"], "family_a")
        await rt.preference("vehicle_target", 87)
        await self.flush()
        self.assertEqual(rt.vehicle_targets["family_a"], 87)
        self.assertEqual(rt.snapshot()[0].vehicle_target_soc, 87)
        with patch.object(type(self.hass.services), "async_call", new_callable=AsyncMock) as call:
            await rt.command("start")
            await self.flush()
            self.feedback(alw=True,nrg=[230,0,0,0,0,0,0,0,0,0,0,1380])
            await self.flush()
            await rt.preference("vehicle_target",40)
            await self.flush()
            self.assertFalse(rt.gate.armed)
            self.assertEqual(call.await_args.args[:2],("switch","turn_off"))
            self.feedback()
            await self.flush()
        self.hass.states.async_set("binary_sensor.family_a_at_site","off")
        self.hass.states.async_set("binary_sensor.family_b_at_site","on")
        await self.flush()
        self.assertEqual(rt.data["vehicle_id"],"family_b")
        self.assertEqual(rt.data["prefs"]["vehicle_target"],80)
        await rt.preference("vehicle_target",94)
        await self.flush()
        self.assertEqual(rt.vehicle_targets["family_a"],40)
        self.assertEqual(rt.vehicle_targets["family_b"],94)
        self.hass.states.async_set("binary_sensor.family_b_at_site","off")
        self.hass.states.async_set("binary_sensor.fallback_at_site","on")
        await self.flush()
        self.assertEqual(rt.data["vehicle_id"],"fallback")
        self.assertFalse(rt.data["vehicle_soc_configured"])

    def outputs(self):
        self.hass.states.async_set("switch.test_allow", "off")
        self.hass.states.async_set(
            "number.test_current", "6", {"unit_of_measurement": "A", "min": 6, "max": 32, "step": 1}
        )
        self.hass.states.async_set("select.test_phase", "1", {"options": ["1", "3"]})
        self.feedback()
        return dict(
            control_enabled=True,
            exclusive_control_confirmed=True,
            allow_output="switch.test_allow",
            current_output="number.test_current",
            phase_output="select.test_phase",
            current_change_delay_s=0,
        )

    async def test_climate_request_checks_site_at_press_and_never_arms(self):
        from homeassistant.exceptions import HomeAssistantError
        from homeassistant.helpers import entity_registry
        entry = await self.create(**self.preheat_options())
        rt = entry.runtime_data
        rows = entity_registry.async_get(self.hass).entities.values()
        entity = next(r.entity_id for r in rows if r.unique_id == entry.entry_id + "_control_climate_family")
        calls = []

        async def press(*args, **kwargs):
            calls.append(args)

        async def request():
            await self.hass.services.async_call("button", "press", {"entity_id": entity}, blocking=True)

        from custom_components.carcharge_observer import button
        with patch.object(button, "_target", return_value="button.example_climate"):
            self.hass.states.async_set("binary_sensor.family_at_site", "off")
            with self.assertRaises(HomeAssistantError):
                await request()
            self.hass.states.async_set("binary_sensor.family_at_site", "on")
            self.hass.states.async_set("binary_sensor.family_preheat", "unavailable")
            with self.assertRaises(HomeAssistantError):
                await request()
            self.hass.states.async_set("binary_sensor.family_preheat", "off")
            await self.flush()
            original = type(self.hass.services).async_call

            async def intercept(service, domain, name, data=None, *args, **kwargs):
                if data and data.get("entity_id") == "button.example_climate":
                    return await press(domain, name, data)
                return await original(service, domain, name, data, *args, **kwargs)

            with patch.object(type(self.hass.services), "async_call", intercept):
                await request()
                with self.assertRaises(HomeAssistantError):
                    await request()
        self.assertEqual(calls, [("button", "press", {"entity_id": "button.example_climate"})])
        self.assertFalse(rt.gate.armed)
        self.assertFalse(rt.prefs["preheat_grid"])

    async def test_immediate_climate_stop_requires_confirmed_active_car_and_is_separate(self):
        from homeassistant.exceptions import HomeAssistantError
        from homeassistant.helpers import entity_registry
        from custom_components.carcharge_observer import button

        native = "button.example_preheat_stop"
        calls = []
        original = type(self.hass.services).async_call

        async def intercept(service, domain, name, data=None, *args, **kwargs):
            if data and data.get("entity_id") == native:
                calls.append((domain, name, data))
                return
            return await original(service, domain, name, data, *args, **kwargs)

        with patch.object(button, "_target", side_effect=lambda *a, **kw: native if kw.get("stop") else None):
            entry = await self.create(**self.preheat_options())
            rt = entry.runtime_data
            registry = entity_registry.async_get(self.hass)
            entity = registry.async_get_entity_id("button", "carcharge_observer",
                                                  entry.entry_id + "_control_stop_climate_family")
            self.assertTrue(entity)

            async def stop():
                await self.hass.services.async_call("button", "press", {"entity_id": entity}, blocking=True)

            with patch.object(type(self.hass.services), "async_call", intercept):
                for climate, site in [("off", "on"), ("unavailable", "on"), ("on", "off")]:
                    self.hass.states.async_set("binary_sensor.family_preheat", climate)
                    self.hass.states.async_set("binary_sensor.family_at_site", site)
                    with self.assertRaises(HomeAssistantError):
                        await stop()
                self.hass.states.async_set("binary_sensor.family_at_site", "on")
                await self.flush()
                rt.climate_until = time.monotonic() + 15
                await stop()
                with self.assertRaises(HomeAssistantError):
                    await stop()
        self.assertEqual(calls, [("button", "press", {"entity_id": native})])
        self.assertFalse(rt.gate.armed)
        self.assertFalse(rt.gate.owned)

    async def test_matching_climate_device_only(self):
        from types import SimpleNamespace as Obj
        from custom_components.carcharge_observer import button
        signal = Obj(platform="mbapi2020", device_id="one", config_entry_id="site",
                     unique_id="example_preclimatestatus", disabled_by=None)
        start = Obj(platform="mbapi2020", device_id="one", config_entry_id="site", disabled_by=None)
        profile = {"preheat_entity": "binary_sensor.climate"}
        self.hass.states.async_set("button.example_climate", "unknown")
        items = {"binary_sensor.climate": signal, "button.example_climate": start}
        with patch.object(button.er, "async_get") as registry:
            registry.return_value.async_get.side_effect = items.get
            registry.return_value.async_get_entity_id.return_value = "button.example_climate"
            self.assertEqual(button._target(self.hass, profile), "button.example_climate")
            registry.return_value.async_get_entity_id.assert_called_with(
                "button", "mbapi2020", "example_btn_preheat_start_now")
            stop = Obj(platform="mbapi2020", device_id="one", config_entry_id="site", disabled_by=None)
            items["button.example_stop"] = stop
            registry.return_value.async_get_entity_id.return_value = "button.example_stop"
            self.assertEqual(button._target(self.hass, profile, stop=True, registry_only=True), "button.example_stop")
            self.assertIsNone(button._target(self.hass, profile, stop=True))
            self.hass.states.async_set("button.example_stop", "unknown")
            self.assertEqual(button._target(self.hass, profile, stop=True), "button.example_stop")
            registry.return_value.async_get_entity_id.assert_called_with(
                "button", "mbapi2020", "example_btn_preheat_stop_now")
            stop.config_entry_id = "another"
            self.assertIsNone(button._target(self.hass, profile, stop=True))
            stop.config_entry_id = "site"
            stop.device_id = "two"
            self.assertIsNone(button._target(self.hass, profile, stop=True))
            registry.return_value.async_get_entity_id.return_value = "button.example_climate"
            start.device_id = "two"
            self.assertIsNone(button._target(self.hass, profile))

    async def test_preheat_grid_below_reserve_waits_for_discharge_cap(self):
        opts = self.preheat_options()
        opts.update(battery_power_entity="sensor.test_battery", battery_soc_entity="sensor.test_soc",
                    battery_current_output="number.test_battery_limit", battery_reduced_current_a=0.5,
                    battery_min_soc_pct=15)
        attrs = {"unit_of_measurement": "A", "min": 0, "max": 25, "step": .1}
        self.hass.states.async_set("number.test_battery_limit", 25, attrs)
        self.hass.states.async_set("sensor.test_soc", 14.7, {"unit_of_measurement": "%"})
        entry = await self.create(**opts)
        rt = entry.runtime_data
        await rt.preference("preheat_grid", True)
        await self.flush()
        with patch.object(type(self.hass.services), "async_call", new_callable=AsyncMock) as call:
            self.hass.states.async_set("binary_sensor.family_preheat", "on")
            await self.flush()
            self.assertTrue(rt.preheat.active)
            self.assertEqual(call.await_args.args[:2], ("number", "set_value"))
            self.assertFalse(any(c.args[:2] == ("switch", "turn_on") for c in call.await_args_list))
            self.hass.states.async_set("number.test_battery_limit", .5, attrs)
            await self.flush()
            self.assertEqual(call.await_args.args[:2], ("switch", "turn_on"))
            self.assertEqual(rt.data["proposed_current"], 6)
            self.assertEqual(rt.policy.reserve_pct, 15)

    async def test_explicit_start_for_already_active_climate(self):
        entry = await self.create(**self.preheat_options())
        rt = entry.runtime_data
        await rt.preference("preheat_grid", True)
        await self.flush()
        with patch.object(type(self.hass.services), "async_call", new_callable=AsyncMock) as call:
            rt.preheat.observed_once = False
            rt.preheat.seen.clear()
            self.hass.states.async_set("binary_sensor.family_preheat", "on")
            await self.flush()
            self.assertFalse(rt.gate.owned)
            await rt.command("start")
            await self.flush()
            self.assertTrue(rt.preheat.active)
            self.assertEqual(call.await_args.args[:2], ("switch", "turn_on"))
            self.assertEqual(rt.data["proposed_current"], 6)

    async def test_manual_below_reserve_charges_to_vehicle_target_after_cap(self):
        opts = self.preheat_options()
        opts.update(battery_power_entity="sensor.test_battery", battery_soc_entity="sensor.test_soc",
                    battery_current_output="number.test_battery_limit", battery_reduced_current_a=0.5,
                    battery_min_soc_pct=15)
        attrs = {"unit_of_measurement": "A", "min": 0, "max": 25, "step": .1}
        self.hass.states.async_set("number.test_battery_limit", 25, attrs)
        self.hass.states.async_set("sensor.test_soc", 14.6, {"unit_of_measurement": "%"})
        self.hass.states.async_set("sensor.family_soc", 97, {"unit_of_measurement": "%"})
        entry = await self.create(**opts)
        rt = entry.runtime_data
        await rt.preference("vehicle_target", 100)
        await rt.preference("current", 6)
        await self.flush()
        with patch.object(type(self.hass.services), "async_call", new_callable=AsyncMock) as call:
            await rt.command("start")
            await self.flush()
            self.assertEqual(call.await_args.args[:2], ("number", "set_value"))
            self.assertFalse(any(c.args[:2] == ("switch", "turn_on") for c in call.await_args_list))
            self.hass.states.async_set("number.test_battery_limit", .5, attrs)
            await self.flush()
            self.assertEqual(call.await_args.args[:2], ("switch", "turn_on"))
            self.feedback(alw=True, nrg=[230,0,0,0,0,0,0,0,0,0,0,1380])
            await self.flush()
            self.hass.states.async_set("sensor.family_soc", 100, {"unit_of_measurement": "%"})
            await self.flush()
            self.assertFalse(rt.gate.armed)
            self.assertEqual(call.await_args.args[:2], ("switch", "turn_off"))

    def preheat_options(self, *, automatic=False, active=False, at_site=True):
        options=self.outputs()
        self.hass.states.async_set('binary_sensor.family_at_site','on' if at_site else 'off')
        self.hass.states.async_set('binary_sensor.family_preheat','on' if active else 'off')
        self.hass.states.async_set('sensor.family_soc',99,{'unit_of_measurement':'%'})
        options['vehicle_profiles']=[{'id':'family','name':'Family car','soc_entity':'sensor.family_soc',
             'identity_entity':'binary_sensor.family_at_site','identity_value':'on',
             'identity_is_wallbox_specific':True,'preheat_entity':'binary_sensor.family_preheat',
             'preheat_value':'on','auto_takeover':automatic}]
        return options

    async def test_grid_opt_in_does_not_replay_and_revocation_stops_preheat(self):
        entry = await self.create(**self.preheat_options())
        rt = entry.runtime_data
        self.assertFalse(rt.prefs['preheat_grid'])
        with patch.object(type(self.hass.services), 'async_call', new_callable=AsyncMock) as call:
            self.hass.states.async_set('binary_sensor.family_preheat', 'on')
            await self.flush()
            await rt.preference('preheat_grid', True)
            await self.flush()
            call.assert_not_awaited()
            self.hass.states.async_set('binary_sensor.family_preheat', 'off')
            await self.flush()
            self.hass.states.async_set('binary_sensor.family_preheat', 'on')
            await self.flush()
            self.assertTrue(rt.preheat.active)
            self.feedback(alw=True,nrg=[230,0,0,0,0,0,0,0,0,0,0,1380])
            await self.flush()
            await rt.preference('preheat_grid', False)
            await self.flush()
            self.assertFalse(rt.preheat.active)
            self.assertEqual(call.await_args.args[:2], ('switch', 'turn_off'))

    async def test_preheat_starts_at_minimum_above_target_and_stop_latches(self):
        entry=await self.create(**self.preheat_options())
        rt=entry.runtime_data
        await rt.preference('preheat_grid', True)
        await self.flush()
        with patch.object(type(self.hass.services),'async_call',new_callable=AsyncMock) as call:
            self.hass.states.async_set('binary_sensor.family_preheat','on')
            await self.flush()
            self.assertTrue(rt.preheat.active)
            self.assertEqual(call.await_args.args[:2],('switch','turn_on'))
            self.assertEqual(rt.data['proposed_current'],6)
            self.feedback(alw=True,nrg=[230,0,0,0,0,0,0,0,0,0,0,1380])
            await self.flush()
            await rt.command('stop')
            self.feedback()
            await self.flush()
            call.reset_mock()
            rt.schedule()
            await self.flush()
            self.assertFalse(rt.preheat.active)
            self.assertFalse(rt.gate.armed)
            call.assert_not_awaited()

    async def test_preheat_excludes_other_site_and_does_not_start_from_boot_on(self):
        for at_site in (False,True):
            entry=await self.create(**self.preheat_options(active=True,at_site=at_site))
            await entry.runtime_data.preference('preheat_grid', True)
            with patch.object(type(self.hass.services),'async_call',new_callable=AsyncMock) as call:
                entry.runtime_data.schedule()
                await self.flush()
                self.assertFalse(entry.runtime_data.gate.armed)
                call.assert_not_awaited()
            await self.hass.config_entries.async_remove(entry.entry_id)

    async def test_general_takeover_requires_site_and_actual_running_charge(self):
        options=self.preheat_options(automatic=True)
        self.hass.states.async_set('sensor.family_soc',40,{'unit_of_measurement':'%'})
        entry=await self.create(**options)
        rt=entry.runtime_data
        self.assertFalse(rt.gate.armed)
        with patch.object(type(self.hass.services),'async_call',new_callable=AsyncMock) as call:
            self.feedback(alw=True,amp=10,nrg=[230,0,0,0,0,0,0,0,0,0,0,2300])
            await self.flush()
            self.assertTrue(rt.gate.armed)
            self.assertEqual(rt.prefs['current'],10)
            call.assert_not_awaited()

    async def test_preheat_metadata_updates_live_without_reloading_owned_session(self):
        import copy
        options=self.preheat_options()
        self.hass.states.async_set('sensor.family_soc',40,{'unit_of_measurement':'%'})
        entry=await self.create(**options)
        rt=entry.runtime_data
        with patch.object(type(self.hass.services),'async_call',new_callable=AsyncMock) as call:
            await rt.command('start')
            self.feedback(alw=True,nrg=[230,0,0,0,0,0,0,0,0,0,0,1380])
            await self.flush()
            updated=copy.deepcopy(rt.settings)
            updated['vehicle_profiles'][0]['auto_takeover']=True
            call.reset_mock()
            self.hass.config_entries.async_update_entry(entry,options=updated)
            await self.flush()
            self.assertIs(entry.runtime_data,rt)
            self.assertTrue(rt.gate.armed)
            self.assertTrue(rt.settings['vehicle_profiles'][0]['auto_takeover'])
            call.assert_not_awaited()

    async def test_ui_adoption_retains_current_change_deadline_and_emits_no_start(self):
        opts = self.outputs() | {"current_change_delay_s": 30}
        entry = await self.create(**opts)
        rt = entry.runtime_data
        await rt.preference("mode", "MAN")
        await rt.preference("current", 10)
        requested = rt.last_current_request_at
        self.feedback(alw=True, nrg=[230,0,0,0,0,0,0,0,0,0,0,1380])
        await self.flush()
        with patch.object(type(self.hass.services), "async_call", new_callable=AsyncMock) as call:
            await rt.command("start")
            await self.flush()
            self.assertTrue(rt.gate.owned)
            self.assertTrue(rt.gate.armed)
            self.assertEqual(rt.memory.current_target_since, requested)
            call.assert_not_awaited()

    def feedback(self, **changes):
        self.hass.states.async_set(
            "sensor.test_feedback",
            str(time.time()),
            payload(alw=False, amp=6, psm=1, fsp=True, nrg=[230, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0]) | changes,
        )

    async def test_install_no_commands_and_native_controls(self):
        with patch.object(type(self.hass.services), "async_call", new_callable=AsyncMock) as call:
            entry = await self.create(**self.outputs())
            call.assert_not_awaited()
            rt = entry.runtime_data
            self.assertFalse(rt.gate.owned)
            self.assertFalse(rt.gate.armed)
            from homeassistant.helpers import entity_registry

            rows = [
                x for x in entity_registry.async_get(self.hass).entities.values() if x.config_entry_id == entry.entry_id
            ]
            self.assertEqual(len(rows), 22)
            self.assertEqual(sum(r.domain == "switch" and r.unique_id == f"{entry.entry_id}_control_manual_three_phase" for r in rows), 1)
            self.assertEqual(sum(r.domain == "switch" and r.unique_id == f"{entry.entry_id}_control_preheat_grid" for r in rows), 1)

    async def test_manual_phase_switch_is_not_start_and_preserves_auto(self):
        with patch.object(type(self.hass.services), "async_call", new_callable=AsyncMock) as call:
            entry = await self.create(**self.outputs())
            rt = entry.runtime_data
            await rt.preference("phase", "1 PH")
            await rt.preference("mode", "MAN")
            await rt.preference("manual_three_phase", True)
            await self.flush()
            self.assertEqual(rt.target_phase(rt.snapshot()[0])[0], 3)
            with self.assertRaisesRegex(ValueError, "manual_three_phase_locked"):
                await rt.preference("phase", "1 PH")
            await rt.preference("phase", "3 PH")
            await rt.preference("mode", "AUTO")
            await self.flush()
            self.assertEqual(rt.prefs["phase"], "1 PH")
            self.assertEqual(rt.target_phase(rt.snapshot()[0])[0], 1)
            call.assert_not_awaited()

    async def test_current_ack_then_start_and_stop(self):
        with patch.object(type(self.hass.services), "async_call", new_callable=AsyncMock) as call:
            entry = await self.create(**self.outputs())
            rt = entry.runtime_data
            await rt.preference("current", 10)
            await self.flush()
            call.assert_not_awaited()
            await rt.command("start")
            await self.flush()
            self.assertEqual(call.await_args.args[:2], ("number", "set_value"))
            self.assertEqual(call.await_count, 1)
            self.feedback(amp=10)
            await self.flush()
            self.assertEqual(call.await_args.args[:2], ("switch", "turn_on"))
            self.feedback(amp=10, alw=True, nrg=[230, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 2300])
            await self.flush()
            await rt.command("stop")
            await self.flush()
            self.assertEqual(call.await_args.args[:2], ("switch", "turn_off"))
            self.feedback(amp=10)
            await self.flush()
            self.assertFalse(rt.gate.owned)

    async def test_prefs_persist_reload_without_start(self):
        with patch.object(type(self.hass.services), "async_call", new_callable=AsyncMock) as call:
            entry = await self.create(**self.outputs())
            await entry.runtime_data.preference("current", 12)
            await self.flush()
            await self.hass.config_entries.async_reload(entry.entry_id)
            await self.flush()
            self.assertEqual(entry.runtime_data.prefs["current"], 12)
            self.assertFalse(entry.runtime_data.gate.armed)
            call.assert_not_awaited()

    async def test_explicit_stop_stops_external_charge_and_attempts_with_missing_feedback(self):
        entry = await self.create(**self.outputs())
        rt = entry.runtime_data
        self.feedback(alw=True, nrg=[230, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 1380])
        await self.flush()
        self.assertFalse(rt.gate.owned)
        with patch.object(type(self.hass.services), "async_call", new_callable=AsyncMock) as call:
            await rt.command("stop")
            self.assertEqual(call.await_args.args[:2], ("switch", "turn_off"))
            self.assertFalse(rt.gate.armed)
            self.feedback()
            await self.flush()
            self.assertFalse(rt.gate.owned)
            self.hass.states.async_remove("sensor.test_feedback")
            await self.flush()
            call.reset_mock()
            await rt.command("stop")
            self.assertEqual(call.await_args.args[:2], ("switch", "turn_off"))
            self.assertFalse(rt.gate.armed)

    async def test_explicit_stop_is_sent_even_if_journal_write_fails(self):
        entry = await self.create(**self.outputs())
        rt = entry.runtime_data
        with patch.object(type(self.hass.services), "async_call", new_callable=AsyncMock) as call:
            with patch.object(rt.store, "async_save", new_callable=AsyncMock, side_effect=OSError("test storage failure")):
                await rt.command("stop")
            self.assertEqual(call.await_args.args[:2], ("switch", "turn_off"))
            self.assertFalse(rt.gate.armed)

    async def test_startup_output_wait_preserves_preferences(self):
        entry = await self.create(**self.outputs())
        rt = entry.runtime_data
        await rt.preference("wallbox_profile", "22 kW")
        await rt.preference("phase", "3 PH")
        await rt.preference("battery_soc_limit", 26)
        await self.hass.config_entries.async_unload(entry.entry_id)
        self.hass.states.async_remove("number.test_current")
        with patch.object(type(self.hass.services), "async_call", new_callable=AsyncMock) as call:
            self.assertFalse(await self.hass.config_entries.async_setup(entry.entry_id))
            self.assertEqual(entry.state.value, "setup_retry")
            saved = await rt.store.async_load()
            self.assertEqual(saved["prefs"]["wallbox_profile"], "22 kW")
            self.assertEqual(saved["prefs"]["phase"], "3 PH")
            self.hass.states.async_set("number.test_current", "6", {"unit_of_measurement": "A", "min": 6, "max": 32, "step": 1})
            self.assertTrue(await self.hass.config_entries.async_reload(entry.entry_id))
            await self.flush()
            self.assertEqual(entry.runtime_data.prefs["wallbox_profile"], "22 kW")
            self.assertEqual(entry.runtime_data.prefs["battery_soc_limit"], 26)
            self.assertFalse(entry.runtime_data.gate.armed)
            call.assert_not_awaited()

    async def test_failed_storage_read_does_not_replace_preferences(self):
        from custom_components.carcharge_observer.active import ActiveRuntime
        entry = await self.create(**self.outputs())
        settings = entry.runtime_data.settings
        await self.hass.config_entries.async_unload(entry.entry_id)
        rt = ActiveRuntime(self.hass, entry, settings)
        with patch.object(type(rt.store), "async_load", new_callable=AsyncMock, side_effect=OSError("unreadable")), patch.object(type(rt.store), "async_save", new_callable=AsyncMock) as save:
            with self.assertRaises(OSError):
                await rt.initialize()
            await rt.shutdown()
            save.assert_not_awaited()

    async def test_missing_storage_limit_holds_charging_but_explicit_stop_works(self):
        opts = self.outputs()
        opts.update(battery_power_entity="sensor.test_battery", battery_soc_entity="sensor.test_soc", battery_current_output="number.test_battery_limit")
        attrs = {"unit_of_measurement": "A", "min": 0, "max": 25, "step": .1}
        self.hass.states.async_set("number.test_battery_limit", 25, attrs)
        entry = await self.create(**opts)
        rt = entry.runtime_data
        await rt.preference("battery_use", True)
        with patch.object(type(self.hass.services), "async_call", new_callable=AsyncMock) as call:
            await rt.command("start")
            await self.flush()
            self.feedback(alw=True, nrg=[230, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 1380])
            await self.flush()
            call.reset_mock()
            self.hass.states.async_set("sensor.test_soc", "unavailable", {"unit_of_measurement": "%"})
            await self.flush()
            self.assertTrue(rt.gate.armed)
            self.assertEqual(rt.data["action"], "waiting_battery")
            call.assert_not_awaited()
            self.hass.states.async_set("sensor.test_soc", 60, {"unit_of_measurement": "%"})
            await self.flush()
            self.hass.states.async_set("number.test_battery_limit", "unavailable", attrs)
            await rt.preference("battery_use", False)
            await self.flush()
            self.assertTrue(rt.gate.armed)
            self.assertEqual(rt.data["action"], "waiting_battery")
            call.assert_not_awaited()
            await rt.preference("current", 12)
            await self.flush()
            call.assert_not_awaited()
            await rt.command("stop")
            await self.flush()
            self.assertEqual(call.await_args.args[:2], ("switch", "turn_off"))

    async def test_wrong_vehicle_blocks_start(self):
        opts = self.outputs()
        opts["vehicle_profiles"] = [
            {
                "id": k,
                "name": k,
                "soc_entity": "sensor." + k + "_soc",
                "identity_entity": "binary_sensor." + k + "_charging",
                "identity_value": "on",
            }
            for k in ("car_a", "car_b")
        ]
        for k in ("car_a", "car_b"):
            self.hass.states.async_set("sensor." + k + "_soc", 25 if k == "car_a" else 90, {"unit_of_measurement": "%"})
            self.hass.states.async_set("binary_sensor." + k + "_charging", "on" if k == "car_b" else "off")
        with patch.object(type(self.hass.services), "async_call", new_callable=AsyncMock) as call:
            entry = await self.create(**opts)
            rt = entry.runtime_data
            await rt.preference("vehicle", "car_a")
            with self.assertRaisesRegex(ValueError, "conflict"):
                await rt.command("start")
            call.assert_not_awaited()
            self.assertFalse(rt.gate.owned)

    async def test_auto_soc_uses_matched_car_not_other(self):
        opts = self.outputs()
        opts["vehicle_profiles"] = [
            {
                "id": k,
                "name": k,
                "soc_entity": "sensor." + k + "_soc",
                "identity_entity": "binary_sensor." + k + "_charging",
                "identity_value": "on",
            }
            for k in ("car_a", "car_b")
        ]
        for k in ("car_a", "car_b"):
            self.hass.states.async_set("sensor." + k + "_soc", 25 if k == "car_a" else 90, {"unit_of_measurement": "%"})
            self.hass.states.async_set("binary_sensor." + k + "_charging", "on" if k == "car_a" else "off")
        with patch.object(type(self.hass.services), "async_call", new_callable=AsyncMock) as call:
            entry = await self.create(**opts)
            rt = entry.runtime_data
            await rt.command("start")
            await self.flush()
            self.assertEqual(rt.vehicle_lock.profile_id, "car_a")
            self.assertEqual(rt.snapshot()[0].vehicle_soc.value, 25)
            self.assertEqual(call.await_args.args[:2], ("switch", "turn_on"))
            self.feedback(alw=True, nrg=[230, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 1380])
            await self.flush()
            self.hass.states.async_set("binary_sensor.car_b_charging", "on")
            await self.flush()
            self.assertFalse(rt.gate.armed)
            self.assertEqual(call.await_args.args[:2], ("switch", "turn_off"))

    async def test_setup_vehicle_editor_add_edit_remove(self):

        result = await self.hass.config_entries.flow.async_init(
            "carcharge_observer", context={"source": "user"}, data=settings(configure_vehicles=True)
        )
        fid = result["flow_id"]
        self.assertEqual(result["step_id"], "vehicles")
        result = await self.hass.config_entries.flow.async_configure(fid, {"action": "add"})
        self.assertEqual(result["step_id"], "vehicle")
        self.hass.states.async_set("sensor.car_a_soc", 30, {"unit_of_measurement": "%"})
        result = await self.hass.config_entries.flow.async_configure(
            fid, {"name": "Family car", "soc_entity": "sensor.car_a_soc", "identity_value": "on"}
        )
        self.assertEqual(result["step_id"], "vehicles")
        result = await self.hass.config_entries.flow.async_configure(fid, {"action": "finish"})
        self.assertEqual(result["type"], "create_entry")
        await self.flush()
        entry = result["result"]
        profile = entry.data["vehicle_profiles"][0]
        self.assertEqual(profile["name"], "Family car")
        self.assertEqual(profile["soc_entity"], "sensor.car_a_soc")
        self.assertFalse(entry.runtime_data.settings["control_enabled"])
        result = await self.hass.config_entries.options.async_init(entry.entry_id)
        result = await self.hass.config_entries.options.async_configure(
            result["flow_id"],
            {
                k: v
                for k, v in entry.data.items()
                if v != ""
                and k
                not in (
                    "vehicle_profiles",
                    "target_enabled",
                    "soc_current_enabled",
                    "reserve_enabled",
                    "full_battery_enabled",
                )
            }
            | {"configure_vehicles": True},
        )
        fid = result["flow_id"]
        result = await self.hass.config_entries.options.async_configure(fid, {"action": "edit:" + profile["id"]})
        result = await self.hass.config_entries.options.async_configure(
            fid, {"name": "Renamed car", "identity_value": "on"}
        )
        result = await self.hass.config_entries.options.async_configure(fid, {"action": "finish"})
        await self.flush()
        self.assertEqual(entry.options["vehicle_profiles"][0]["soc_entity"], "")
        self.assertEqual(entry.options["vehicle_profiles"][0]["id"], profile["id"])
        result = await self.hass.config_entries.options.async_init(entry.entry_id)
        result = await self.hass.config_entries.options.async_configure(
            result["flow_id"],
            {
                k: v
                for k, v in (dict(entry.data) | dict(entry.options)).items()
                if v != ""
                and k
                not in (
                    "vehicle_profiles",
                    "target_enabled",
                    "soc_current_enabled",
                    "reserve_enabled",
                    "full_battery_enabled",
                )
            }
            | {"configure_vehicles": True},
        )
        fid = result["flow_id"]
        result = await self.hass.config_entries.options.async_configure(fid, {"action": "remove:" + profile["id"]})
        self.assertEqual(result["step_id"], "remove_vehicle")
        await self.hass.config_entries.options.async_configure(fid, {"confirm": True})
        result = await self.hass.config_entries.options.async_configure(fid, {"action": "finish"})
        await self.flush()
        self.assertEqual(entry.options["vehicle_profiles"], [])

    async def test_no_soc_profile_direct_and_session_change(self):
        opts = self.outputs()
        opts["vehicle_profiles"] = [
            {"id": k, "name": k, "soc_entity": "", "identity_entity": "", "identity_value": "on"}
            for k in ("car_a", "car_b")
        ]
        with patch.object(type(self.hass.services), "async_call", new_callable=AsyncMock):
            entry = await self.create(**opts)
            rt = entry.runtime_data
            await rt.preference("vehicle", "car_a")
            await rt.command("start")
            await self.flush()
            self.assertEqual(rt.snapshot()[0].mode.value, "manual_direct")
            with self.assertRaisesRegex(ValueError, "stop_before"):
                await rt.preference("vehicle", "car_b")
            self.assertFalse(await self.hass.config_entries.async_unload(entry.entry_id))
            self.feedback(alw=True, nrg=[230, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 1380])
            await self.flush()
            await rt.command("stop")
            await self.flush()
            self.feedback()
            await self.flush()
            await rt.preference("vehicle", "car_b")
            await rt.command("start")
            await self.flush()
            self.assertEqual(rt.vehicle_lock.profile_id, "car_b")

    async def test_missing_car_soc_stops_never_uses_other(self):
        opts = self.outputs()
        opts["vehicle_profiles"] = [
            {"id": k, "name": k, "soc_entity": "sensor." + k + "_soc", "identity_entity": "", "identity_value": "on"}
            for k in ("car_a", "car_b")
        ]
        for k in ("car_a", "car_b"):
            self.hass.states.async_set("sensor." + k + "_soc", 25, {"unit_of_measurement": "%"})
        with patch.object(type(self.hass.services), "async_call", new_callable=AsyncMock) as call:
            entry = await self.create(**opts)
            rt = entry.runtime_data
            await rt.preference("vehicle", "car_a")
            await rt.command("start")
            await self.flush()
            self.feedback(alw=True, nrg=[230, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 1380])
            await self.flush()
            self.hass.states.async_set("sensor.car_a_soc", "unavailable", {"unit_of_measurement": "%"})
            await self.flush()
            self.assertIsNone(rt.snapshot()[0].vehicle_soc)
            self.assertFalse(rt.gate.armed)
            self.assertEqual(rt.gate.error, "vehicle_soc_invalid")
            self.assertEqual(call.await_args.args[:2], ("switch", "turn_off"))

    async def test_restart_reconciles_running_charge_without_changing_outputs(self):
        with patch.object(type(self.hass.services), "async_call", new_callable=AsyncMock) as call:
            entry = await self.create(**self.outputs())
            rt = entry.runtime_data
            await rt.store.async_save({"prefs": rt.prefs | {"current":16,"phase":"3 PH"}, "journal": {"owned": True,"armed":True}})
            self.feedback(alw=True,amp=10, nrg=[230, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 2300])
            await self.flush()
            with patch.object(rt.store, "async_save", new_callable=AsyncMock):
                await self.hass.config_entries.async_reload(entry.entry_id)
                await self.flush()
            resumed=entry.runtime_data
            self.assertTrue(resumed.gate.armed)
            self.assertEqual(resumed.prefs['current'],10)
            self.assertEqual(resumed.prefs['phase'],'1 PH')
            call.assert_not_awaited()

    async def test_restart_does_not_start_stopped_wallbox_and_preserves_pending_stop(self):
        with patch.object(type(self.hass.services), "async_call", new_callable=AsyncMock) as call:
            entry=await self.create(**self.outputs())
            rt=entry.runtime_data
            await rt.store.async_save({"prefs":rt.prefs,"journal":{"owned":True,"armed":True}})
            with patch.object(rt.store,"async_save",new_callable=AsyncMock):
                await self.hass.config_entries.async_reload(entry.entry_id)
                await self.flush()
            self.assertFalse(entry.runtime_data.gate.armed)
            call.assert_not_awaited()
            rt=entry.runtime_data
            await rt.store.async_save({"prefs":rt.prefs,"journal":{"owned":True,"armed":False,"pending":{"kind":"allow","value":False}}})
            self.feedback(alw=True,nrg=[230,0,0,0,0,0,0,0,0,0,0,1380])
            await self.flush()
            with patch.object(rt.store,"async_save",new_callable=AsyncMock):
                await self.hass.config_entries.async_reload(entry.entry_id)
                await self.flush()
            self.assertFalse(entry.runtime_data.gate.armed)
            self.assertEqual(call.await_args.args[:2],("switch","turn_off"))

    async def test_restart_waits_without_outputs_until_feedback_returns(self):
        with patch.object(type(self.hass.services), "async_call", new_callable=AsyncMock) as call:
            entry=await self.create(**self.outputs())
            rt=entry.runtime_data
            await rt.store.async_save({"prefs":rt.prefs,"journal":{"owned":True,"armed":True}})
            self.hass.states.async_set('sensor.test_feedback','unavailable')
            await self.flush()
            with patch.object(rt.store,"async_save",new_callable=AsyncMock):
                await self.hass.config_entries.async_reload(entry.entry_id)
                await self.flush()
            self.assertEqual(entry.runtime_data.gate.status,'waiting_reconcile')
            call.assert_not_awaited()
            self.feedback(alw=True,nrg=[230,0,0,0,0,0,0,0,0,0,0,1380])
            await self.flush()
            self.assertTrue(entry.runtime_data.gate.armed)
            call.assert_not_awaited()

    async def test_target_uses_selected_car_and_stop(self):
        opts = self.outputs()
        opts["vehicle_profiles"] = [
            {"id": k, "name": k, "soc_entity": "sensor." + k + "_soc", "identity_entity": "", "identity_value": "on"}
            for k in ("car_a", "car_b")
        ]
        self.hass.states.async_set("sensor.car_a_soc", 25, {"unit_of_measurement": "%"})
        self.hass.states.async_set("sensor.car_b_soc", 95, {"unit_of_measurement": "%"})
        with patch.object(type(self.hass.services), "async_call", new_callable=AsyncMock) as call:
            entry = await self.create(**opts)
            rt = entry.runtime_data
            await rt.preference("vehicle", "car_a")
            await rt.command("start")
            await self.flush()
            self.assertTrue(rt.gate.armed)
            self.feedback(alw=True, nrg=[230, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 1380])
            await self.flush()
            await rt.preference("vehicle_target", 90)
            await self.flush()
            self.assertTrue(rt.gate.armed)
            self.assertEqual(rt.vehicle_targets["car_a"], 90)
            await rt.preference("vehicle_target", 24)
            await self.flush()
            self.assertFalse(rt.gate.armed)
            self.assertEqual(call.await_args.args[:2], ("switch", "turn_off"))

    async def test_current_stabilization_keeps_running_charge(self):
        from dataclasses import replace

        opts = self.outputs()
        opts["current_change_delay_s"] = 30
        with patch.object(type(self.hass.services), "async_call", new_callable=AsyncMock) as call:
            entry = await self.create(**opts)
            rt = entry.runtime_data
            await rt.command("start")
            await self.flush()
            self.feedback(alw=True, nrg=[230, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 1380])
            await self.flush()
            call.reset_mock()
            await rt.preference("current", 12)
            await self.flush()
            call.assert_not_awaited()
            self.assertTrue(rt.gate.armed)
            self.assertEqual(rt.data["reason"], "current_stabilizing")
            rt.memory = replace(rt.memory, current_target_since=rt.memory.current_target_since - 31)
            self.feedback(alw=True, nrg=[230, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 1380])
            await self.flush()
            self.assertEqual(call.await_args.args[:2], ("number", "set_value"))
            self.assertEqual(call.await_args.args[2]["value"], 12)
            self.feedback(amp=12, alw=True, nrg=[230, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 2760])
            await self.flush()
            call.reset_mock()
            await rt.preference("current", 8)
            await self.flush()
            call.assert_not_awaited()
            self.assertEqual(rt.data["reason"], "current_stabilizing")
            rt.memory = replace(rt.memory, current_target_since=rt.memory.current_target_since - 31)
            self.feedback(amp=12, alw=True, nrg=[230, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 2760])
            await self.flush()
            self.assertEqual(call.await_args.args[2]["value"], 8)

    async def test_current_delay_changes_live_without_stop_or_restart(self):
        from dataclasses import replace
        entry = await self.create(**(self.outputs() | {"current_change_delay_s":30}))
        rt=entry.runtime_data
        self.feedback(alw=True,nrg=[230,0,0,0,0,0,0,0,0,0,0,1380])
        await self.flush()
        with patch.object(type(self.hass.services), "async_call", new_callable=AsyncMock) as call:
            await rt.command("start")
            await self.flush()
            await rt.preference("current_delay",3)
            await rt.preference("current",10)
            await self.flush()
            self.assertTrue(rt.gate.armed)
            self.assertEqual(rt.policy.current_change_delay_s,3)
            call.assert_not_awaited()
            rt.memory=replace(rt.memory,current_target_since=rt.memory.current_target_since-3.1)
            self.feedback(alw=True,nrg=[230,0,0,0,0,0,0,0,0,0,0,1380])
            await self.flush()
            self.assertEqual(call.await_args.args[:2],("number","set_value"))
            self.assertEqual(call.await_args.args[2]["value"],10)
            self.assertFalse(any(c.args[:2]==("switch","turn_off") for c in call.await_args_list))

    async def test_native_service_route_and_live_telemetry(self):
        from homeassistant.helpers import entity_registry
        from homeassistant.core import callback

        outputs = []

        @callback
        def fake_output(call):
            outputs.append((call.service, dict(call.data)))

        self.hass.services.async_register("switch", "turn_on", fake_output)
        self.hass.services.async_register("switch", "turn_off", fake_output)
        entry = await self.create(**self.outputs())
        rt = entry.runtime_data
        rows = {
            r.unique_id: r.entity_id
            for r in entity_registry.async_get(self.hass).entities.values()
            if r.config_entry_id == entry.entry_id
        }
        # Loading the native Switch platform registers its entity services.
        # Install the synthetic wallbox transport after that registration.
        self.hass.services.async_register("switch", "turn_on", fake_output)
        self.hass.services.async_register("switch", "turn_off", fake_output)
        self.assertEqual(outputs, [])
        reason = self.hass.states.get(rows[entry.entry_id + "_reason"])
        self.assertFalse(reason.attributes["observation_only"])
        self.assertTrue(reason.attributes["control_status"]["telemetry"]["feedbackValid"])
        await self.hass.services.async_call(
            "number",
            "set_value",
            {"entity_id": rows[entry.entry_id + "_control_vehicle_target"], "value": 90},
            blocking=True,
        )
        await self.flush()
        self.assertEqual(rt.prefs["vehicle_target"], 90)
        self.assertEqual(outputs, [])
        await self.hass.services.async_call(
            "button", "press", {"entity_id": rows[entry.entry_id + "_control_start"]}, blocking=True
        )
        await self.flush()
        self.assertTrue(outputs, rt.data)
        self.assertEqual(outputs[-1][0], "turn_on")
        self.feedback(alw=True, nrg=[230, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 1380])
        await self.flush()
        self.assertEqual(rt.data["telemetry"]["power"], 1380)
        self.assertTrue(rt.data["owned"])
        self.assertEqual(rt.data["telemetry"]["phases"], 1)
        await self.hass.services.async_call(
            "button", "press", {"entity_id": rows[entry.entry_id + "_control_stop"]}, blocking=True
        )
        await self.flush()
        self.assertEqual(outputs[-1][0], "turn_off")
        self.feedback()
        await self.flush()
        self.assertFalse(rt.data["owned"])

    async def test_selected_car_soc_visible_before_start_no_output(self):
        opts = self.outputs()
        opts["vehicle_profiles"] = [
            {
                "id": "family",
                "name": "Family car",
                "soc_entity": "sensor.family_soc",
                "identity_entity": "",
                "identity_value": "on",
            }
        ]
        self.hass.states.async_set("sensor.family_soc", 42, {"unit_of_measurement": "%"})
        with patch.object(type(self.hass.services), "async_call", new_callable=AsyncMock) as call:
            entry = await self.create(**opts)
            rt = entry.runtime_data
            await rt.preference("vehicle", "family")
            await self.flush()
            self.assertEqual(rt.data["vehicle_soc"], 42)
            self.assertTrue(rt.data["vehicle_soc_configured"])
            self.assertFalse(rt.data["owned"])
            call.assert_not_awaited()

    async def test_live_house_target_updates_in_man_and_external_target_is_preserved(self):
        opts = self.outputs() | dict(
            target_mode="curve",
            target_enabled=True,
            pv_entity="sensor.test_pv",
            battery_power_entity="sensor.test_battery",
            battery_soc_entity="sensor.test_soc",
            target_offset_pct=5,
        )
        self.hass.states.async_set("sensor.test_pv", 8000, {"unit_of_measurement": "W"})
        self.hass.states.async_set("sensor.test_battery", 0, {"unit_of_measurement": "W"})
        self.hass.states.async_set("sensor.test_soc", 90, {"unit_of_measurement": "%"})
        with patch.object(type(self.hass.services), "async_call", new_callable=AsyncMock) as call:
            entry = await self.create(**opts)
            rt = entry.runtime_data
            await rt.preference("house_target", 75)
            await self.flush()
            self.assertEqual(rt.data["display_target_pct"], 80)
            self.assertEqual(rt.data["prefs"]["house_target"], 75)
            self.assertEqual(rt.prefs["mode"], "MAN")
            call.assert_not_awaited()

    async def test_departure_native_action_identity_and_plan_checks(self):
        from homeassistant.helpers import entity_registry
        from custom_components.carcharge_observer import departure
        from types import SimpleNamespace as Obj

        # MBAPI2020 registers lowercase entity IDs but routes services by uppercase VIN.
        vin = "DEMO0000000000001"
        profile = {"preheat_entity": "binary_sensor.family_preheat",
                   "identity_entity": "binary_sensor.family_at_site", "identity_is_wallbox_specific": True}
        def signal(suffix):
            return Obj(platform="mbapi2020", device_id="one", config_entry_id="site",
                       unique_id=f"{vin.lower()}_{suffix}", disabled_by=None)
        items = {profile["preheat_entity"]: signal("preclimatestatus"),
                 "sensor.plan_mode": signal("departuretimemode"), "sensor.plan_time": signal("departuretime")}
        lookup = {("sensor", "mbapi2020", row.unique_id): name for name, row in items.items()}
        with patch.object(entity_registry, "async_get") as registry:
            registry.return_value.async_get.side_effect = items.get
            registry.return_value.async_get_entity_id.side_effect = lambda *key: lookup.get(key)
            link = departure.binding(self.hass, profile)
            self.assertEqual(link, (vin, "sensor.plan_mode", "sensor.plan_time"))
            items["sensor.plan_time"].config_entry_id = "other"
            self.assertIsNone(departure.binding(self.hass, profile))
            items["sensor.plan_time"].config_entry_id = "site"
            items["sensor.plan_mode"].device_id = "two"
            self.assertIsNone(departure.binding(self.hass, profile))

    async def test_local_climate_across_midnight_and_manual_takeover(self):
        from homeassistant.exceptions import HomeAssistantError
        from homeassistant.helpers import entity_registry
        from custom_components.carcharge_observer import button, departure
        link = ("DEMO0000000000001", "sensor.plan_mode", "sensor.plan_time")
        from datetime import datetime, timedelta, timezone
        from custom_components.carcharge_observer import datetime as dates

        self.hass.states.async_set(link[1], "0")
        self.hass.states.async_set(link[2], "07:15")
        calls = []
        start, stop = "button.native_start", "button.native_stop"
        signal = "binary_sensor.family_preheat"
        for name in (start, stop):
            self.hass.states.async_set(name, "unknown")

        def target(hass, profile, *, stop=False, registry_only=False):
            return "button.native_stop" if stop else "button.native_start"

        base = (datetime.now(timezone.utc) + timedelta(days=1)).replace(hour=23, minute=45, second=0, microsecond=0)
        end = base + timedelta(minutes=20)
        original = type(self.hass.services).async_call

        async def route(service, domain, action, data=None, *args, **kwargs):
            if domain == "button" and action == "press" and data["entity_id"] in (start, stop):
                calls.append(data["entity_id"])
                self.hass.states.async_set(calls[-1], datetime.now(timezone.utc).isoformat())
                return
            return await original(service, domain, action, data, *args, **kwargs)

        with (patch.object(button, "binding", return_value=link),
              patch("custom_components.carcharge_observer.time.binding", return_value=link),
              patch.object(departure, "binding", return_value=link),
              patch.object(button, "_target", side_effect=target),
              patch.object(dates, "local_now", return_value=base) as now,
              patch.object(type(self.hass.services), "async_call", route)):
            entry = await self.create(**self.preheat_options())
            rt = entry.runtime_data
            planner = rt.departures["family"]
            registry = entity_registry.async_get(self.hass)

            def entity(domain, key):
                return registry.async_get_entity_id(domain, "carcharge_observer", entry.entry_id + "_control_" + key + "_family")

            duration = entity("number", "climate_minutes")
            clock = entity("time", "departure")
            cancel = entity("button", "cancel_departure")

            async def submit(when):
                await self.hass.services.async_call("datetime", "set_value", {
                    "entity_id": planner.entity_id, "datetime": when}, blocking=True)

            async def minutes(value):
                await self.hass.services.async_call("number", "set_value", {
                    "entity_id": duration, "value": value}, blocking=True)

            async def tick(when):
                now.return_value = when
                await self.hass.async_block_till_done()
                await planner._tick(None)
                await self.hass.async_block_till_done()

            self.assertEqual(float(self.hass.states.get(duration).state), 10)
            for mode in ("1", "2", "unavailable"):
                self.hass.states.async_set(link[1], mode)
                with self.assertRaises(HomeAssistantError):
                    await submit(end)
            self.hass.states.async_set(link[1], "0")
            await minutes(30)
            self.assertEqual((await rt.store.async_load())["climate_minutes"]["family"], 30)
            with self.assertRaises(HomeAssistantError):
                await submit(end)
            await minutes(5)
            await self.hass.services.async_call("time", "set_value", {"entity_id": clock, "time": "00:05:00"}, blocking=True)
            self.assertEqual(planner.record["start"], end.timestamp() - 300)
            await minutes(10)
            self.assertEqual(planner.record["minutes"], 5)
            await self.hass.services.async_call("button", "press", {"entity_id": cancel}, blocking=True)
            self.assertFalse(planner.record)
            await submit(end)
            self.assertEqual(planner.extra_state_attributes["local_start"], base.strftime("%Y-%m-%dT23:55"))
            self.assertEqual(self.hass.states.get(clock).state, "00:05:00")
            self.assertEqual((await planner.store.async_load())["stage"], "scheduled")
            await tick(end - timedelta(minutes=11))
            self.assertFalse(calls)
            await tick(end - timedelta(minutes=10))
            self.assertEqual(calls, [start])
            self.assertEqual(planner.record["stage"], "starting")
            self.hass.states.async_set(signal, "on")
            await tick(end - timedelta(minutes=9))
            self.assertEqual(planner.record["stage"], "running")
            await tick(end)
            await tick(end)
            self.assertEqual(calls, [start, stop])
            self.hass.states.async_set(signal, "off")
            await tick(end + timedelta(seconds=5))
            self.assertEqual(planner.record["stage"], "done")
            self.assertFalse(rt.gate.armed)

            # A manual cycle must never be stopped, including a later takeover.
            end += timedelta(hours=1)
            await submit(end)
            self.hass.states.async_set(signal, "on")
            await tick(end - timedelta(minutes=10))
            await tick(end)
            self.assertEqual(planner.record["stage"], "skipped")
            self.assertEqual(calls, [start, stop])
            self.hass.states.async_set(signal, "off")
            end += timedelta(hours=1)
            await submit(end)
            rt.climate_until = 0
            self.hass.states.async_set("binary_sensor.family_at_site", "off")
            await tick(end - timedelta(minutes=10))
            await tick(end - timedelta(minutes=9))
            self.assertEqual(planner.record["stage"], "missed")
            self.hass.states.async_set("binary_sensor.family_at_site", "on")
            await tick(end)
            self.assertEqual(calls, [start, stop])
            end += timedelta(hours=1)
            await submit(end)
            await tick(end - timedelta(minutes=10))
            self.hass.states.async_set(signal, "on")
            await tick(end - timedelta(minutes=9))
            self.hass.states.async_set(start, "another-start")
            await tick(end)
            self.assertEqual(planner.record["stage"], "skipped")
            self.assertEqual(calls, [start, stop, start])
            self.hass.states.async_set(signal, "off")
            rt.climate_until = 0
            end += timedelta(hours=1)
            await submit(end)
            await tick(end - timedelta(minutes=10))
            await tick(end - timedelta(minutes=8))
            await tick(end)
            self.assertEqual(planner.record["stage"], "failed")
            self.assertEqual(calls, [start, stop, start, start])

    async def test_local_appointment_reload_and_missed_start(self):
        from datetime import datetime, timedelta, timezone
        from custom_components.carcharge_observer import button, departure, datetime as dates
        link = ("DEMO0000000000001", "sensor.plan_mode", "sensor.plan_time")
        self.hass.states.async_set(link[1], "0")
        self.hass.states.async_set(link[2], "05:10")
        base = (datetime.now(timezone.utc) + timedelta(days=1)).replace(second=0, microsecond=0)
        with (patch.object(button, "binding", return_value=link),
              patch("custom_components.carcharge_observer.time.binding", return_value=link),
              patch.object(departure, "binding", return_value=link),
              patch.object(button, "_target", return_value="button.example_climate"),
              patch.object(dates, "local_now", return_value=base) as now,
              patch.object(dates.DatedDeparture, "_press", new_callable=AsyncMock) as press):
            entry = await self.create(**self.preheat_options())
            rt = entry.runtime_data
            rt.climate_minutes["family"] = 15
            await rt.save()
            target = base + timedelta(hours=2)
            await rt.departures["family"].async_set_value(target)
            for stage in ("scheduled", "missed"):
                if stage == "missed":
                    now.return_value = target - timedelta(minutes=14, seconds=59)
                await self.hass.config_entries.async_reload(entry.entry_id)
                await self.hass.async_block_till_done()
                planner = entry.runtime_data.departures["family"]
                self.assertEqual(entry.runtime_data.climate_minutes["family"], 15)
                self.assertEqual(planner.record["stage"], stage)
                await planner._tick(None)
                press.assert_not_awaited()

    async def test_dst_departure_rejects_missing_or_ambiguous_wall_times(self):
        from datetime import datetime
        from zoneinfo import ZoneInfo
        from homeassistant.exceptions import HomeAssistantError
        from custom_components.carcharge_observer.datetime import validate_date
        tz = ZoneInfo("Europe/Berlin")
        for month, day in ((3, 29), (10, 25)):
            now = datetime(2026, month, day, 0, tzinfo=tz)
            with self.assertRaises(HomeAssistantError):
                validate_date(now, now.replace(hour=2, minute=30))
            validate_date(now, now.replace(hour=3, minute=30))
