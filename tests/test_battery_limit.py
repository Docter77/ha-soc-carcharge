import importlib
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock
from test_generic_mapping import NAME, row

BatteryLimit = importlib.import_module(NAME + ".battery_limit").BatteryLimit


class BatteryLimitTests(unittest.IsolatedAsyncioTestCase):
    def runtime(self):
        rows = {"number.battery": row(25, "A", 1000)}
        return SimpleNamespace(
            settings={"battery_current_output": "number.battery", "battery_reduced_current_a": 0.5},
            hass=SimpleNamespace(states=rows, services=SimpleNamespace(async_call=AsyncMock())),
            gate=SimpleNamespace(owned=True, armed=True),
            prefs={"mode": "MAN", "battery_use": False, "battery_soc_limit": 30},
            policy=SimpleNamespace(power_max_age_s=60),
            save=AsyncMock(),
        )

    async def test_man_protects_hardware_floor_even_with_lower_user_floor(self):
        rt = self.runtime()
        rt.settings["battery_min_soc_pct"] = 15
        rt.prefs.update(battery_use=True, battery_soc_limit=5)
        cap = BatteryLimit(rt)
        sample = self.snapshot(1000)
        sample.battery_soc.value = 14.7
        self.assertFalse(await cap.update(sample))
        self.assertEqual(cap.lease["requested"], 0.5)
        rt.hass.states["number.battery"] = row(0.5, "A", 1001)
        sample.now = 1001
        self.assertTrue(await cap.update(sample))

    def snapshot(self, now):
        return SimpleNamespace(now=now, battery_soc=SimpleNamespace(value=40, valid=lambda *a: True))

    async def test_cap_requires_readback_and_restores_only_owned_change(self):
        rt = self.runtime()
        cap = BatteryLimit(rt)
        self.assertFalse(await cap.update(self.snapshot(1000)))
        self.assertEqual(cap.lease["previous"], 25)
        self.assertEqual(rt.hass.services.async_call.await_args.args[2]["value"], 0.5)
        self.assertEqual(cap.lease["pending"], "cap")
        rt.hass.states["number.battery"] = row(0.5, "A", 1001)
        self.assertTrue(await cap.update(self.snapshot(1001)))
        rt.gate.owned = False
        self.assertFalse(await cap.update(self.snapshot(1002)))
        self.assertEqual(rt.hass.services.async_call.await_args.args[2]["value"], 25)
        rt.hass.states["number.battery"] = row(25, "A", 1003)
        self.assertTrue(await cap.update(self.snapshot(1003)))
        self.assertIsNone(cap.lease)

    async def test_external_change_is_not_overwritten(self):
        rt = self.runtime()
        cap = BatteryLimit(
            rt, {"entity": "number.battery", "previous": 25, "requested": 0.5, "pending": None, "sent_at": 900}
        )
        rt.hass.states["number.battery"] = row(10, "A", 1000)
        self.assertFalse(await cap.update(self.snapshot(1000)))
        rt.hass.services.async_call.assert_not_awaited()
        self.assertIsNone(cap.error)
        self.assertIsNone(cap.lease)
        rt.gate.owned = False
        self.assertTrue(await cap.update(self.snapshot(1001)))
        rt.hass.services.async_call.assert_not_awaited()

    async def test_reserve_restores_latest_manual_limit_not_start_value(self):
        rt = self.runtime()
        cap = BatteryLimit(rt)
        await cap.update(self.snapshot(1000))
        for t, limit in ((1001, 15), (1004, 16)):
            rt.hass.states["number.battery"] = row(.5, "A", t)
            self.assertTrue(await cap.update(self.snapshot(t)))
            rt.hass.states["number.battery"] = row(limit, "A", t+1)
            self.assertFalse(await cap.update(self.snapshot(t+1)))
            self.assertIsNone(cap.error)
            self.assertFalse(await cap.update(self.snapshot(t+2)))
            self.assertEqual(cap.lease["previous"], limit)
            cap = BatteryLimit(rt, cap.lease)
        rt.hass.states["number.battery"] = row(.5, "A", 1007)
        rt.gate.owned = False
        await cap.update(self.snapshot(1007))
        self.assertEqual([c.args[2]["value"] for c in rt.hass.services.async_call.await_args_list],
                         [.5, .5, .5, 16])

    async def test_old_or_invalid_readback_cannot_disown_a_confirmed_cap(self):
        rt = self.runtime()
        cap = BatteryLimit(rt)
        await cap.update(self.snapshot(1000))
        rt.hass.states["number.battery"] = row(.5, "A", 1001)
        self.assertTrue(await cap.update(self.snapshot(1001)))
        for sample in (row(9, "A", 999), row(-1, "A", 1002), row("unavailable", "A", 1002)):
            rt.hass.states["number.battery"] = sample
            self.assertFalse(await cap.update(self.snapshot(1002)))
            self.assertIsNone(cap.error)
            self.assertEqual(cap.lease["previous"], 25)
        self.assertEqual(rt.hass.services.async_call.await_count, 1)

    async def test_never_raise_a_stricter_external_limit(self):
        rt = self.runtime()
        cap = BatteryLimit(rt)
        rt.hass.states["number.battery"] = row(.2, "A", 1000)
        self.assertTrue(await cap.update(self.snapshot(1000)))
        self.assertIsNone(cap.lease)
        rt.hass.services.async_call.assert_not_awaited()

    async def test_edit_during_restore_journal_cancels_stale_write(self):
        rt = self.runtime()
        cap = BatteryLimit(rt)
        await cap.update(self.snapshot(1000))
        rt.hass.states["number.battery"] = row(.5, "A", 1001)
        self.assertTrue(await cap.update(self.snapshot(1001)))
        rt.gate.owned = False
        rt.save.side_effect = lambda: rt.hass.states.update({"number.battery": row(12, "A", 1003)})
        self.assertFalse(await cap.update(self.snapshot(1002)))
        self.assertTrue(await cap.update(self.snapshot(1003)))
        self.assertIsNone(cap.lease)
        self.assertIsNone(cap.error)
        self.assertEqual(rt.hass.services.async_call.await_count, 1)

    async def test_unused_limit_outage_above_floor_does_not_interrupt_man(self):
        rt = self.runtime()
        rt.prefs["battery_use"] = True
        rt.hass.states["number.battery"] = row("unavailable", "A", 1000)
        cap = BatteryLimit(rt)
        self.assertTrue(await cap.update(self.snapshot(1000)))
        self.assertIsNone(cap.error)
        rt.hass.services.async_call.assert_not_awaited()

    async def test_required_limit_outage_waits_and_recovers(self):
        rt = self.runtime()
        cap = BatteryLimit(rt)
        rt.hass.states["number.battery"] = row("unavailable", "A", 1000)
        self.assertFalse(await cap.update(self.snapshot(1000)))
        self.assertIsNone(cap.error)
        self.assertFalse(await cap.update(self.snapshot(1013)))
        self.assertIsNone(cap.error)
        rt.hass.states["number.battery"] = row(25, "A", 1014)
        self.assertFalse(await cap.update(self.snapshot(1014)))
        self.assertEqual(cap.lease["requested"], 0.5)
        rt.hass.states["number.battery"] = row(0.5, "A", 1015)
        self.assertTrue(await cap.update(self.snapshot(1015)))

    async def test_required_limit_outage_keeps_waiting_without_fault(self):
        rt = self.runtime()
        cap = BatteryLimit(rt)
        rt.hass.states["number.battery"] = row("unavailable", "A", 1000)
        self.assertFalse(await cap.update(self.snapshot(1000)))
        self.assertFalse(await cap.update(self.snapshot(1020)))
        self.assertIsNone(cap.error)
        self.assertFalse(await cap.update(self.snapshot(1400)))
        self.assertIsNone(cap.error)
        rt.hass.services.async_call.assert_not_awaited()

    async def test_applied_write_is_confirmed_even_if_service_reported_error(self):
        rt = self.runtime()
        cap = BatteryLimit(rt)
        rt.hass.services.async_call.side_effect = TimeoutError()
        self.assertFalse(await cap.update(self.snapshot(1000)))
        self.assertIsNone(cap.error)
        self.assertEqual(cap.lease["transport_error"], "TimeoutError")
        rt.hass.states["number.battery"] = row(0.5, "A", 1002)
        self.assertTrue(await cap.update(self.snapshot(1002)))
        self.assertIsNone(cap.error)

    async def test_stop_does_not_forget_an_inflight_cap_before_readback(self):
        rt = self.runtime()
        cap = BatteryLimit(rt)
        await cap.update(self.snapshot(1000))
        rt.gate.owned = rt.gate.armed = False
        self.assertFalse(await cap.update(self.snapshot(1001)))
        self.assertIsNotNone(cap.lease)
        rt.hass.states["number.battery"] = row(0.5, "A", 1002)
        self.assertFalse(await cap.update(self.snapshot(1002)))
        self.assertEqual(cap.lease["requested"], 25)

    async def test_slow_readback_waits_without_stop_or_repeated_writes(self):
        rt = self.runtime()
        cap = BatteryLimit(rt)
        await cap.update(self.snapshot(1000))
        self.assertFalse(await cap.update(self.snapshot(1600)))
        self.assertIsNone(cap.error)
        self.assertEqual(rt.hass.services.async_call.await_count, 1)
        rt.hass.states["number.battery"] = row(0.5, "A", 1601)
        self.assertTrue(await cap.update(self.snapshot(1601)))

    async def test_missing_storage_soc_waits_without_fault_or_write(self):
        rt = self.runtime()
        cap = BatteryLimit(rt)
        snapshot = self.snapshot(1000)
        snapshot.battery_soc = None
        self.assertFalse(await cap.update(snapshot))
        self.assertIsNone(cap.error)
        rt.hass.services.async_call.assert_not_awaited()
