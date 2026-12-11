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
            self.assertEqual(len(rows), 15)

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

    async def test_recovered_owned_journal_only_stops(self):
        with patch.object(type(self.hass.services), "async_call", new_callable=AsyncMock) as call:
            entry = await self.create(**self.outputs())
            rt = entry.runtime_data
            await rt.store.async_save({"prefs": rt.prefs, "journal": {"owned": True}})
            self.feedback(alw=True, nrg=[230, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 1380])
            await self.flush()
            with patch.object(rt.store, "async_save", new_callable=AsyncMock):
                await self.hass.config_entries.async_reload(entry.entry_id)
                await self.flush()
            self.assertFalse(entry.runtime_data.gate.armed)
            self.assertEqual(call.await_args.args[:2], ("switch", "turn_off"))
            self.assertTrue(all(c.args[:2] == ("switch", "turn_off") for c in call.await_args_list))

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
            self.hass.states.async_set("sensor.car_a_soc", 80, {"unit_of_measurement": "%"})
            await self.flush()
            self.assertFalse(rt.gate.armed)
            self.assertEqual(call.await_args.args[:2], ("switch", "turn_off"))

    async def test_current_stabilization_keeps_running_charge(self):
        from dataclasses import replace

        opts = self.outputs()
        opts["current_change_delay_s"] = 40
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
            rt.memory = replace(rt.memory, current_target_since=rt.memory.current_target_since - 41)
            self.feedback(alw=True, nrg=[230, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 1380])
            await self.flush()
            self.assertEqual(call.await_args.args[:2], ("number", "set_value"))
            self.assertEqual(call.await_args.args[2]["value"], 12)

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
