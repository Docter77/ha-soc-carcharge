"""Isolated real-HA instance; synthetic states, no production config or device I/O."""

import asyncio
import importlib.util
import json
from pathlib import Path
import shutil
import tempfile
import time
import unittest
from unittest.mock import AsyncMock, patch

ROOT = Path(__file__).resolve().parents[1]
DOMAIN = "carcharge_observer"
HAS_HA = importlib.util.find_spec("homeassistant") is not None


def settings(**overrides):
    if overrides.get("target_enabled"):
        overrides.setdefault("pv_entity", "sensor.test_pv")
    return {
        "feedback_entity": "sensor.test_feedback",
        "grid_entity": "sensor.test_grid",
        "cable_entity": "sensor.test_cable",
        "hardware_entity": "sensor.test_hardware",
        **overrides,
    }


def payload(**changes):
    return {
        "amp": 6,
        "psm": 2,
        "fsp": False,
        "car": 2,
        "alw": True,
        "err": 0,
        "nrg": [230, 230, 230, 0, 0, 0, 0, 0, 0, 0, 0, 4140],
        **changes,
    }


class PackagedCoreTests(unittest.TestCase):
    def test_core_byte_identical(self):
        originals = ROOT / "carcharge_core"
        bundled = ROOT / "custom_components" / DOMAIN / "core"
        self.assertEqual({p.name for p in originals.glob("*.py")}, {p.name for p in bundled.glob("*.py")})
        for path in originals.glob("*.py"):
            self.assertEqual(path.read_bytes(), (bundled / path.name).read_bytes(), path.name)

    def test_translation_fields_and_sensor_names(self):
        root = ROOT / "custom_components" / DOMAIN
        en = json.loads((root / "strings.json").read_text(encoding="utf-8"))
        for lang in ("en", "de"):
            other = json.loads((root / "translations" / f"{lang}.json").read_text(encoding="utf-8"))
            self.assertEqual(set(en["config"]["step"]["user"]["data"]), set(other["config"]["step"]["user"]["data"]))
            self.assertEqual(len(other["entity"]["sensor"]), 6)


@unittest.skipUnless(HAS_HA, "Requires isolated Home Assistant environment")
class HAObserverTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        from homeassistant import loader
        from homeassistant.auth import auth_manager_from_config
        from homeassistant.config_entries import ConfigEntries
        from homeassistant.core import HomeAssistant
        from homeassistant.helpers import (
            area_registry,
            device_registry,
            entity_registry,
            floor_registry,
            label_registry,
            issue_registry,
            frame,
        )

        self.tmp = tempfile.TemporaryDirectory(prefix="carcharge-observer-test-")
        shutil.copytree(
            ROOT / "custom_components" / DOMAIN,
            Path(self.tmp.name) / "custom_components" / DOMAIN,
            ignore=shutil.ignore_patterns("__pycache__"),
        )
        self.hass = HomeAssistant(self.tmp.name)
        self.hass.config.time_zone = "UTC"
        self.hass.config.skip_pip = True
        loader.async_setup(self.hass)
        frame.async_setup(self.hass)
        device_registry.async_setup(self.hass)
        self.hass.config_entries = ConfigEntries(self.hass, {})
        await self.hass.config_entries.async_initialize()
        for registry in (
            floor_registry,
            area_registry,
            label_registry,
            device_registry,
            entity_registry,
            issue_registry,
        ):
            await registry.async_load(self.hass)
        self.hass.auth = await auth_manager_from_config(self.hass, [], [])
        self.seed()

    def seed(self):
        self.hass.states.async_set("sensor.test_feedback", str(time.time()), payload())
        for entity, value, unit in (
            ("grid", -1200, "W"),
            ("cable", 32, "A"),
            ("hardware", 16, "A"),
            ("battery", 300, "W"),
            ("soc", 60, "%"),
            ("pv", 8000, "W"),
            ("target", 7, "A"),
        ):
            self.hass.states.async_set(f"sensor.test_{entity}", value, {"unit_of_measurement": unit})

    async def asyncTearDown(self):
        # This is the disposable test instance, not the running home server.
        await self.hass.async_stop(force=True)
        self.tmp.cleanup()

    async def create(self, **overrides):
        result = await self.hass.config_entries.flow.async_init(
            DOMAIN, context={"source": "user"}, data=settings(**overrides)
        )
        self.assertEqual(result["type"], "create_entry", result)
        await self.hass.async_block_till_done()
        entry = result["result"]
        self.assertEqual(entry.state.value, "loaded")
        return entry

    async def flush(self):
        await self.hass.async_block_till_done()
        await asyncio.sleep(0.3)
        await self.hass.async_block_till_done()

    async def test_rules_are_derived_and_not_individually_switchable(self):
        entry = await self.create(
            target_mode="curve",
            pv_entities=["sensor.test_pv"],
            battery_power_entity="sensor.test_battery",
            battery_soc_entity="sensor.test_soc",
            target_enabled=False,
            soc_current_enabled=False,
            full_battery_enabled=False,
            reserve_enabled=False,
        )
        cfg = entry.runtime_data.policy
        self.assertTrue(cfg.target_enabled)
        self.assertTrue(cfg.soc_current_enabled)
        self.assertEqual(cfg.full_battery_soc_pct, 96)
        self.assertEqual(cfg.reserve_pct, 30)
        form = await self.hass.config_entries.options.async_init(entry.entry_id)
        names = {k.schema for k in form["data_schema"].schema}
        self.assertFalse(
            names.intersection({"target_enabled", "soc_current_enabled", "full_battery_enabled", "reserve_enabled"})
        )
        self.assertIn("target_mode", names)

    async def test_real_setup_six_diagnostics_and_no_commands(self):
        with patch.object(type(self.hass.services), "async_call", new_callable=AsyncMock) as call:
            entry = await self.create(existing_target_entity="sensor.test_target", current_change_delay_s=0)
            runtime = entry.runtime_data
            self.assertIsNone(runtime.update_interval)
            self.assertEqual(runtime.data["proposed_current"], 7)
            self.assertEqual(runtime.data["actual_current"], 6)
            self.assertEqual(runtime.data["comparison"], "same_target")
            from homeassistant.helpers import entity_registry

            rows = [
                r for r in entity_registry.async_get(self.hass).entities.values() if r.config_entry_id == entry.entry_id
            ]
            self.assertEqual(len([r for r in rows if r.domain == "sensor"]), 6)
            self.assertEqual(len([r for r in rows if r.domain in ("number", "select", "switch")]), 13)
            self.assertEqual(sum(r.domain == "switch" and r.unique_id == f"{entry.entry_id}_control_preheat_grid" for r in rows), 1)
            self.assertFalse(any(r.domain == "button" for r in rows))
            self.assertFalse(any(domain == DOMAIN for domain in self.hass.services.async_services()))
            self.hass.states.async_set("sensor.test_grid", -4000, {"unit_of_measurement": "W"})
            await self.flush()
            call.assert_not_awaited()

    async def test_bundled_dashboard_http_and_reload(self):
        from aiohttp.test_utils import TestClient, TestServer

        entry = await self.create()
        async with TestClient(TestServer(self.hass.http.app)) as client:
            assets = ROOT / "custom_components" / DOMAIN / "frontend"
            for path in assets.iterdir():
                response = await client.get("/carcharge_observer_static/" + path.name)
                self.assertEqual(response.status, 200, path.name)
                self.assertEqual(await response.read(), path.read_bytes(), path.name)
            response = await client.get("/carcharge_observer_static/manifest.json")
            self.assertEqual(response.status, 404)
            response = await client.get("/carcharge_observer_static/%2e%2e/manifest.json")
            self.assertNotEqual(response.status, 200)
            await self.hass.config_entries.async_reload(entry.entry_id)
            response = await client.get("/carcharge_observer_static/carcharge-debug-card-v10.js")
            self.assertEqual(response.status, 200)

    def seed_generic(self):
        for eid, value, unit in (
            ("sensor.test_feedback", 4140, "W"),
            ("binary_sensor.test_connected", "on", None),
            ("switch.test_allowed", "on", None),
            ("binary_sensor.test_fault", "off", None),
            ("sensor.test_current", 6, "A"),
            ("sensor.test_phases", 3, None),
            ("sensor.test_voltage", 690, "V"),
        ):
            self.hass.states.async_set(eid, value, {"unit_of_measurement": unit})
        return dict(
            feedback_mode="entities",
            target_mode="surplus",
            connected_entity="binary_sensor.test_connected",
            allowed_entity="switch.test_allowed",
            fault_entity="binary_sensor.test_fault",
            current_entity="sensor.test_current",
            phases_entity="sensor.test_phases",
            voltage_entity="sensor.test_voltage",
        )

    async def test_generic_setup_options_and_no_device_services(self):
        opts = self.seed_generic()
        with patch.object(type(self.hass.services), "async_call", new_callable=AsyncMock) as call:
            entry = await self.create(**opts, current_change_delay_s=0)
            runtime = entry.runtime_data
            self.assertEqual(runtime.data["actual_current"], 6)
            self.assertEqual(runtime.data["proposed_current"], 7)
            flow = await self.hass.config_entries.options.async_init(entry.entry_id)
            result = await self.hass.config_entries.options.async_configure(
                flow["flow_id"], user_input=settings(**opts)
            )
            self.assertEqual(result["type"], "create_entry", result)
            await self.hass.async_block_till_done()
            self.assertEqual(entry.options["feedback_mode"], "entities")
            self.assertTrue(runtime.stopped)
            self.assertIsNone(entry.runtime_data.update_interval)
            call.assert_not_awaited()

    async def test_generic_fault_and_missing_never_assumed_clear(self):
        entry = await self.create(**self.seed_generic())
        self.hass.states.async_set("binary_sensor.test_fault", "on")
        await self.flush()
        self.assertEqual(entry.runtime_data.data["reason"], "charger_fault")
        self.hass.states.async_set("binary_sensor.test_fault", "unavailable")
        await self.flush()
        self.assertEqual(entry.runtime_data.data["reason"], "charger_feedback_invalid")

    async def test_generic_flow_rejects_missing_sources(self):
        result = await self.hass.config_entries.flow.async_init(
            DOMAIN, context={"source": "user"}, data=settings(feedback_mode="entities")
        )
        self.assertEqual(result["type"], "form")
        self.assertEqual(result["errors"]["base"], "generic_sources_required")

    async def test_source_burst_coalesces_and_unrelated_ignored(self):
        entry = await self.create()
        runtime = entry.runtime_data
        before = runtime.batches
        for value in range(10):
            self.hass.states.async_set("sensor.test_grid", -1000 - value, {"unit_of_measurement": "W"})
            self.hass.states.async_set("sensor.unrelated", value)
        await self.flush()
        self.assertEqual(runtime.source_events, 10)
        self.assertEqual(runtime.batches, before + 1)

    async def test_unchanged_telemetry_does_not_republish_diagnostics(self):
        entry = await self.create()
        runtime = entry.runtime_data
        count = runtime.observer.evaluations
        with patch.object(runtime, "async_set_updated_data", wraps=runtime.async_set_updated_data) as publish:
            self.hass.states.async_set("sensor.test_feedback", str(time.time()), payload())
            await self.flush()
            self.assertEqual(runtime.observer.evaluations, count)
            publish.assert_not_called()

    async def test_target_source_changes_both_thresholds_and_no_commands(self):
        self.hass.states.async_set("sensor.test_target_soc", 70, {"unit_of_measurement": "%"})
        with patch.object(type(self.hass.services), "async_call", new_callable=AsyncMock) as call:
            entry = await self.create(
                target_enabled=True,
                battery_target_entity="sensor.test_target_soc",
                battery_power_entity="sensor.test_battery",
                battery_soc_entity="sensor.test_soc",
                surplus_fast_tau_s=20,
                surplus_slow_tau_s=90,
            )
            runtime = entry.runtime_data
            before = runtime.data["pv_on_w"]
            self.hass.states.async_set("sensor.test_target_soc", 85, {"unit_of_measurement": "%"})
            await self.flush()
            self.assertGreater(runtime.data["pv_on_w"], before)
            self.assertGreater(runtime.data["pv_on_w"], runtime.data["pv_off_w"])
            self.assertEqual(runtime.data["surplus_raw_w"], 1200 + 4140 - 300)
            self.hass.states.async_set("sensor.test_target_soc", "unavailable", {"unit_of_measurement": "%"})
            await self.flush()
            self.assertEqual(runtime.data["reason"], "battery_target_invalid_held")
            self.assertEqual(runtime.data["action"], "unchanged")
            call.assert_not_awaited()

    async def test_native_target_options_roundtrip(self):
        self.hass.states.async_set("input_number.target_soc", 70, {"unit_of_measurement": "%"})
        entry = await self.create(battery_power_entity="sensor.test_battery", battery_soc_entity="sensor.test_soc")
        f = await self.hass.config_entries.options.async_init(entry.entry_id)
        data = dict(
            entry.runtime_data.settings,
            target_mode="curve",
            pv_entities=["sensor.test_pv"],
            battery_target_entity="input_number.target_soc",
            target_offset_pct=10,
            surplus_fast_tau_s=20,
            surplus_slow_tau_s=90,
            battery_charge_limit_w=4500,
        )
        result = await self.hass.config_entries.options.async_configure(
            f["flow_id"],
            {
                k: v
                for k, v in data.items()
                if v != "" and k != "vehicle_profiles"
                and k not in ("target_enabled", "soc_current_enabled", "reserve_enabled", "full_battery_enabled")
            },
        )
        self.assertEqual(result["type"], "create_entry", result)
        await self.hass.async_block_till_done()
        self.assertTrue(entry.runtime_data.policy.target_enabled)
        self.assertEqual(entry.runtime_data.policy.target_offset_pct, 10)
        self.assertEqual(entry.runtime_data.data["effective_target_pct"], 80)
        f = await self.hass.config_entries.options.async_init(entry.entry_id)
        del data["battery_target_entity"]
        result = await self.hass.config_entries.options.async_configure(
            f["flow_id"],
            {
                k: v
                for k, v in data.items()
                if v != "" and k != "vehicle_profiles"
                and k not in ("target_enabled", "soc_current_enabled", "reserve_enabled", "full_battery_enabled")
            },
        )
        self.assertEqual(result["type"], "create_entry", result)
        await self.hass.async_block_till_done()
        self.assertEqual(entry.runtime_data.settings["battery_target_entity"], "")

    async def test_invalid_target_setup_is_rejected(self):
        base = settings(
            battery_power_entity="sensor.test_battery", battery_soc_entity="sensor.test_soc", target_enabled=True
        )
        for extra in (
            {"surplus_fast_tau_s": 100, "surplus_slow_tau_s": 20},
            {"battery_max_soc_pct": 130},
            {"battery_conversion_efficiency": 0},
            {"target_offset_pct": float("nan")},
            {"battery_min_soc_pct": 90},
            {"curve_scale": 0},
        ):
            result = await self.hass.config_entries.flow.async_init(
                DOMAIN, context={"source": "user"}, data=base | extra
            )
            self.assertEqual(result["type"], "form", extra)
            self.assertTrue(result["errors"], extra)

    async def test_target_validity_flags_and_unreachable_are_honored(self):
        self.hass.states.async_set(
            "sensor.test_target_soc",
            95,
            {"unit_of_measurement": "%", "target_unreachable": True, "source_b_soc": 110, "calculation_valid": True},
        )
        entry = await self.create(
            target_enabled=True,
            battery_target_entity="sensor.test_target_soc",
            battery_power_entity="sensor.test_battery",
            battery_soc_entity="sensor.test_soc",
        )
        self.assertEqual(entry.runtime_data.data["target_input_pct"], 110)
        self.assertEqual(entry.runtime_data.data["pv_on_w"], 5000)
        self.hass.states.async_set(
            "sensor.test_target_soc", 95, {"unit_of_measurement": "%", "calculation_valid": False}
        )
        await self.flush()
        self.assertIn("target:target_model_invalid", entry.runtime_data.data["issues"])
        self.assertEqual(entry.runtime_data.data["action"], "unchanged")

    async def test_bad_units_unknown_and_restored_are_not_zero(self):
        entry = await self.create()
        runtime = entry.runtime_data
        held = runtime.data["available_power"]
        for value, attrs in (
            (123, {"unit_of_measurement": "V"}),
            ("unavailable", {"unit_of_measurement": "W"}),
            (-1200, {"unit_of_measurement": "W", "restored": True}),
        ):
            self.hass.states.async_set("sensor.test_grid", value, attrs)
            runtime._evaluate()
            self.assertIsNone(runtime.data["proposed_current"])
            self.assertEqual(runtime.data["available_power"], held)
            self.assertTrue(runtime.data["issues"])

    async def test_surplus_only_gap_after_two_minutes_holds_without_service_call(self):
        entry = await self.create(record_replay=True)
        runtime = entry.runtime_data
        held = runtime.data["available_power"]
        self.hass.states.async_set("sensor.test_grid", "unavailable")
        runtime._evaluate()
        from datetime import datetime, timezone

        future = time.time() + 200

        class Future(datetime):
            @classmethod
            def now(cls, tz=None):
                return datetime.fromtimestamp(future, timezone.utc)

        self.hass.states.async_set("sensor.test_feedback", str(future - 0.01), payload())

        # Advance the timestamps of the independently healthy wallbox limits
        # too; this scenario loses only the surplus source, not charger data.
        def healthy_limits(row):
            return (
                future - 0.01
                if row.entity_id in ("sensor.test_cable", "sensor.test_hardware")
                else row.last_reported.timestamp()
            )

        # HA may load isolated integration modules under a fresh namespace per test.
        globals_ = runtime._evaluate.__globals__
        with (
            patch.dict(globals_, datetime=Future),
            patch.dict(globals_["build_snapshot"].__globals__, timestamp=healthy_limits),
            patch.object(type(self.hass.services), "async_call", new_callable=AsyncMock) as call,
        ):
            runtime._evaluate()
            self.assertEqual(runtime.data["action"], "unchanged", runtime.data)
            self.assertEqual(runtime.data["available_power"], held)
            self.assertTrue(runtime.data["reason"].endswith("_held_notice"))
            call.assert_not_awaited()

    async def test_missing_sources_stop_scheduling_after_grace(self):
        entry = await self.create()
        runtime = entry.runtime_data
        for name in ("feedback", "grid", "cable", "hardware"):
            self.hass.states.async_set(f"sensor.test_{name}", "unavailable")
        runtime._evaluate()
        from datetime import datetime, timezone
        from custom_components.carcharge_observer import runtime as mod

        future = time.time() + 200

        class Future(datetime):
            @classmethod
            def now(cls, tz=None):
                return datetime.fromtimestamp(future, timezone.utc)

        with patch.object(mod, "datetime", Future):
            runtime._evaluate()
        self.assertIsNone(runtime._expiry_cancel)
        self.assertIsNone(runtime.data["actual_current"])

    async def test_stale_feedback_blocks_and_recovers(self):
        entry = await self.create()
        self.hass.states.async_set("sensor.test_feedback", str(time.time() - 30), payload())
        entry.runtime_data._evaluate()
        self.assertIsNone(entry.runtime_data.data["actual_current"])
        self.seed()
        entry.runtime_data._evaluate()
        self.assertEqual(entry.runtime_data.data["actual_current"], 6)

    async def test_battery_sign_and_fixed_reserve(self):
        entry = await self.create(
            battery_power_entity="sensor.test_battery",
            battery_soc_entity="sensor.test_soc",
            reserve_enabled=True,
            battery_charge_positive=False,
        )
        runtime = entry.runtime_data
        self.assertEqual(runtime.data["available_power"], 4840)
        self.hass.states.async_set("sensor.test_soc", 10, {"unit_of_measurement": "%"})
        runtime._evaluate()
        self.assertIn("reserve", runtime.data["reason"])
        self.hass.states.async_set("sensor.test_battery", "unavailable")
        runtime._evaluate()
        self.assertIsNone(runtime.data["proposed_current"])

    async def test_flow_duplicate_invalid_missing_and_self_reference(self):
        entry = await self.create()
        duplicate = await self.hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"}, data=settings())
        self.assertEqual(duplicate["reason"], "already_configured")
        for overrides, code in (
            ({"grid_entity": "sensor.missing"}, "source_missing"),
            ({"max_current_a": 0}, "invalid_settings"),
            ({"battery_power_entity": "sensor.test_battery"}, "battery_pair_required"),
            ({"grid_entity": "sensor.carcharge_observer_reason"}, "self_reference"),
        ):
            result = await self.hass.config_entries.flow.async_init(
                DOMAIN, context={"source": "user"}, data=settings(**overrides)
            )
            self.assertEqual(result["errors"]["base"], code)
        self.assertFalse(entry.runtime_data.stopped)

    async def test_renamed_own_entity_cannot_be_input(self):
        entry = await self.create()
        from homeassistant.helpers import entity_registry

        registry = entity_registry.async_get(self.hass)
        row = next(r for r in registry.entities.values() if r.config_entry_id == entry.entry_id and r.domain == "sensor")
        registry.async_update_entity(row.entity_id, new_entity_id="sensor.innocent_name")
        self.hass.states.async_set("sensor.innocent_name", 123, {"unit_of_measurement": "W"})
        result = await self.hass.config_entries.flow.async_init(
            DOMAIN, context={"source": "user"}, data=settings(grid_entity="sensor.innocent_name")
        )
        self.assertEqual(result["errors"]["base"], "self_reference")

    async def test_options_reload_changes_only_observer_and_unload_cleans(self):
        entry = await self.create(record_replay=True)
        before = entry.runtime_data
        result = await self.hass.config_entries.options.async_init(entry.entry_id, data=settings(margin_w=500))
        self.assertEqual(result["type"], "create_entry", result)
        await self.hass.async_block_till_done()
        self.assertTrue(before.stopped)
        self.assertEqual(len(before.records), 0)
        after = entry.runtime_data
        self.assertEqual(after.policy.margin_w, 500)
        self.assertTrue(await self.hass.config_entries.async_unload(entry.entry_id))
        self.assertTrue(after.stopped)
        self.assertIsNone(after._unsubscribe)
        self.assertIsNone(after._expiry_cancel)
        self.assertIsNone(after._batch_cancel)
        count = after.source_events
        self.seed()
        await self.flush()
        self.assertEqual(after.source_events, count)

    async def test_recording_disabled_by_default_and_bounded_replay(self):
        entry = await self.create()
        runtime = entry.runtime_data
        self.assertEqual(len(runtime.records), 0)
        runtime.settings["record_replay"] = True
        for value in range(280):
            self.hass.states.async_set("sensor.test_grid", -1000 - value, {"unit_of_measurement": "W"})
            runtime._evaluate()
        self.assertEqual(len(runtime.records), 256)
        from tools.replay import replay
        from custom_components.carcharge_observer.diagnostics import async_get_config_entry_diagnostics

        diagnostic = await async_get_config_entry_diagnostics(self.hass, entry)
        text = json.dumps(diagnostic)
        self.assertNotIn("sensor.test", text)
        self.assertNotIn(entry.entry_id, text)
        self.assertTrue(all(row["matches"] for row in replay(json.loads(text)["records"])))

    async def test_new_options_roundtrip_full_battery_and_stability(self):
        entry = await self.create(battery_power_entity="sensor.test_battery", battery_soc_entity="sensor.test_soc")
        before = entry.runtime_data
        data = settings(
            battery_power_entity="sensor.test_battery",
            battery_soc_entity="sensor.test_soc",
            reserve_enabled=True,
            reserve_pct=35,
            reserve_restart_gap_pct=2,
            full_battery_enabled=True,
            full_battery_soc_pct=96,
            full_battery_release_gap_pct=2,
            current_change_delay_s=40,
            power_max_skew_s=40,
        )
        with patch.object(type(self.hass.services), "async_call", new_callable=AsyncMock) as call:
            result = await self.hass.config_entries.options.async_init(entry.entry_id, data=data)
            self.assertEqual(result["type"], "create_entry", result)
            await self.hass.async_block_till_done()
            self.assertTrue(before.stopped)
            cfg = entry.runtime_data.policy
            self.assertEqual((cfg.reserve_pct, cfg.full_battery_soc_pct, cfg.current_change_delay_s), (35, 96, 40))
            form = await self.hass.config_entries.options.async_init(entry.entry_id)
            defaults = {k.schema: k.default() for k in form["data_schema"].schema if callable(k.default)}
            self.assertNotIn("full_battery_enabled", defaults)
            self.assertEqual(cfg.full_battery_soc_pct, 96)
            self.assertEqual(defaults["power_max_skew_s"], 40)
            call.assert_not_awaited()

    async def test_options_bad_thresholds_sources_and_units_rejected(self):
        entry = await self.create()
        old = entry.runtime_data
        for extra, code in [
            ({"full_battery_enabled": True}, "battery_pair_required"),
            ({"full_battery_soc_pct": 101}, "invalid_settings"),
            ({"current_change_delay_s": -1}, "invalid_settings"),
            (
                {
                    "battery_power_entity": "sensor.test_battery",
                    "battery_soc_entity": "sensor.test_soc",
                    "reserve_enabled": True,
                    "reserve_pct": 95,
                    "full_battery_enabled": True,
                },
                "invalid_settings",
            ),
            ({"grid_entity": "sensor.test_soc"}, "source_unit_invalid"),
            ({"pv_entity": "sensor.test_target"}, "source_unit_invalid"),
        ]:
            result = await self.hass.config_entries.options.async_init(entry.entry_id, data=settings(**extra))
            self.assertEqual(result["errors"]["base"], code, extra)
            self.assertIs(entry.runtime_data, old)

    async def test_vendor_neutral_w_kw_and_both_sign_conventions(self):
        entry = await self.create(battery_power_entity="sensor.test_battery", battery_soc_entity="sensor.test_soc")
        runtime = entry.runtime_data
        expected = runtime.data["available_power"]
        from custom_components.carcharge_observer.mapping import build_snapshot
        from custom_components.carcharge_observer.core.policy import evaluate

        for grid, battery, invert_grid, invert_battery in [(-1.2, 0.3, True, False), (1.2, -0.3, False, True)]:
            self.hass.states.async_set("sensor.vendor_grid", grid, {"unit_of_measurement": "kW"})
            self.hass.states.async_set("sensor.vendor_battery", battery, {"unit_of_measurement": "kW"})
            data = runtime.settings | {
                "grid_entity": "sensor.vendor_grid",
                "battery_power_entity": "sensor.vendor_battery",
                "grid_import_positive": invert_grid,
                "battery_charge_positive": invert_battery,
            }
            snapshot, issues, _ = build_snapshot(self.hass.states, data, runtime.policy, time.time())
            self.assertEqual(issues, ())
            self.assertEqual(evaluate(runtime.policy, snapshot)[0].available_w, expected)

    async def test_pv_generation_display_never_changes_decision_or_schedules(self):
        self.hass.states.async_set("sensor.test_pv", 5000, {"unit_of_measurement": "W"})
        entry = await self.create(pv_entity="sensor.test_pv")
        runtime = entry.runtime_data
        before = runtime.batches
        for n in range(20):
            self.hass.states.async_set("sensor.test_pv", 6000 + n, {"unit_of_measurement": "W"})
        await self.flush()
        self.assertEqual(runtime.batches, before)
        self.assertFalse(runtime.observer.memory.full_battery_active)

    async def test_diagnostic_attributes_describe_loaded_version_policy_and_sources(self):
        entry = await self.create()
        from custom_components.carcharge_observer.sensor import ObserverSensor

        attrs = ObserverSensor(entry, "reason", None).extra_state_attributes
        self.assertEqual(
            attrs["observer_version"],
            json.loads((ROOT / "custom_components" / DOMAIN / "manifest.json").read_text())["version"],
        )
        self.assertEqual(attrs["policy"]["current_change_delay_s"], 40)
        self.assertEqual(attrs["sources"]["grid_entity"], "sensor.test_grid")
        self.assertTrue(attrs["observation_only"])
        self.assertFalse(attrs["full_battery_active"])

    async def test_soc_current_options_physical_budget_and_no_commands(self):
        self.hass.states.async_set("sensor.test_pv", 6000, {"unit_of_measurement": "W"})
        self.hass.states.async_set("sensor.test_limit", 2500, {"unit_of_measurement": "W"})
        with patch.object(type(self.hass.services), "async_call", new_callable=AsyncMock) as call:
            entry = await self.create(
                target_enabled=True,
                soc_current_enabled=True,
                pv_entities=["sensor.test_pv"],
                discharge_limit_entity="sensor.test_limit",
                battery_power_entity="sensor.test_battery",
                battery_soc_entity="sensor.test_soc",
                battery_discharge_limit_w=4000,
                inverter_ac_limit_w=6000,
                min_current_a=6,
                one_phase_max_current_a=16,
                three_phase_max_current_a=8,
            )
            runtime = entry.runtime_data
            self.assertEqual(runtime.policy.three_phase_max_current_a, 8)
            self.assertIn("sensor.test_limit", runtime.settings.values())
            self.assertIsNotNone(runtime.data["physical_budget_w"])
            self.assertLessEqual(runtime.data["physical_budget_w"], 6000)
            self.hass.states.async_set("sensor.test_limit", "unavailable", {"unit_of_measurement": "W"})
            runtime._evaluate()
            self.assertIn("battery_limit_invalid", runtime.data["reason"])
            call.assert_not_awaited()
