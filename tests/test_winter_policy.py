"""User acceptance cases, entirely offline: no HA/device calls."""

import unittest
from dataclasses import asdict, replace

from carcharge_core.policy import Action, Config, Memory, Mode, Reading, evaluate
from carcharge_core.observer import Observer
from test_policy import sample, at
from tools.replay import replay
from tools import legacy_policy_v002 as legacy


class WinterPolicyTests(unittest.TestCase):
    def charging(self):
        s = sample(
            owner="carcharge",
            has_battery=True,
            battery_discharge_w=Reading(0, 1000),
            battery_soc=Reading(96, 1000),
            grid_export_w=Reading(200, 1000),
            ev_power_w=Reading(2300, 1000),
        )
        return replace(s, charger=replace(s.charger, allowed=True, current_a=10))

    def test_missing_surplus_for_two_hours_keeps_budget_and_charge(self):
        s = self.charging()
        cfg = Config(reserve_pct=35)
        _, m = evaluate(cfg, s)
        for sec in range(1020, 8221, 20):
            d, m = evaluate(cfg, at(s, sec, grid_export_w=None), m)
            self.assertEqual(d.action, Action.NOOP)
            self.assertEqual(d.available_w, 2300)
            self.assertEqual(d.reason.endswith("_notice"), sec >= 1120)
            if sec >= 1120:
                self.assertIsNone(d.next_check_at)

    def test_each_power_source_and_soc_missing_never_stops(self):
        s = self.charging()
        cfg = Config(reserve_pct=35)
        for key in ("grid_export_w", "ev_power_w", "battery_discharge_w", "battery_soc"):
            _, m = evaluate(cfg, s)
            for sec in (1020, 1120, 1300, 5000):
                d, m = evaluate(cfg, at(s, sec, **{key: None}), m)
                self.assertEqual(d.action, Action.NOOP, key)
                self.assertEqual(d.available_w, 2300, key)

    def test_missing_from_start_is_not_fabricated_zero_or_start(self):
        m = Memory()
        for sec in (1000, 1120, 5000):
            d, m = evaluate(Config(), sample(now=sec, grid_export_w=None, owner="carcharge"), m)
            self.assertEqual(d.action, Action.NOOP)
            self.assertIsNone(d.available_w)

    def test_known_reserve_and_error_still_stop_during_power_gap(self):
        s = self.charging()
        for changed in (
            replace(s, battery_soc=Reading(35, 1000), grid_export_w=None),
            replace(s, charger=replace(s.charger, error=True), grid_export_w=None),
            replace(s, mode=Mode.OFF, grid_export_w=None),
        ):
            self.assertEqual(evaluate(Config(reserve_pct=35), changed)[0].action, Action.STOP)

    def test_hardware_cap_still_reduces_during_missing_power(self):
        s = self.charging()
        s = replace(s, grid_export_w=None, charger=replace(s.charger, cable_limit_a=6))
        d, _ = evaluate(Config(), s)
        self.assertEqual((d.action, d.current_a), (Action.SET_CURRENT, 6))

    def test_cloud_timer_does_not_finish_on_missing_power(self):
        s = self.charging()
        cfg = Config()
        d, m = evaluate(cfg, replace(s, grid_export_w=Reading(-2300, 1000)))
        self.assertEqual(d.reason, "cloud_grace")
        d, m = evaluate(cfg, at(s, 1020, grid_export_w=None), m)
        self.assertIsNone(m.shortage_since)
        d, m = evaluate(cfg, at(s, 5000, grid_export_w=Reading(-2300, 5000)), m)
        self.assertEqual(d.next_check_at, 5060)

    def test_equal_fresh_packets_update_hold_age_without_full_evaluations(self):
        s = self.charging()
        o = Observer(Config())
        for sec in range(1000, 1301, 20):
            o.observe(at(s, sec))
        self.assertEqual(o.evaluations, 1)
        d = o.observe(at(s, 1320, grid_export_w=None)).decision
        self.assertEqual(d.next_check_at, 1420)
        self.assertEqual(d.available_w, 2300)

    def test_full_battery_starts_even_without_pv(self):
        s = self.charging()
        cfg = Config(full_battery_soc_pct=96, reserve_pct=35, start_delay_s=0)
        for phases in (1, 3):
            c = replace(s.charger, allowed=False, current_a=6, phases=phases, voltage_sum_v=230 * phases)
            d, m = evaluate(cfg, replace(s, charger=c, grid_export_w=Reading(0, 1000), ev_power_w=Reading(0, 1000)))
            self.assertEqual((d.action, d.current_a), (Action.START, 6))
            self.assertTrue(m.full_battery_active)

    def test_full_battery_hysteresis_at_96_94(self):
        cfg = Config(full_battery_soc_pct=96, reserve_pct=35)
        s = self.charging()
        s = replace(s, grid_export_w=Reading(-2300, 1000))
        m = Memory()
        for i, soc in enumerate([96, 95.99, 96.01, 95, 94.01] * 20):
            sec = 1000 + i * 20
            d, m = evaluate(cfg, at(s, sec, battery_soc=Reading(soc, sec)), m)
            self.assertTrue(m.full_battery_active)
            self.assertNotEqual(d.action, Action.STOP)
        sec += 20
        d, m = evaluate(cfg, at(s, sec, battery_soc=Reading(94, sec)), m)
        self.assertFalse(m.full_battery_active)
        for i, soc in enumerate([94.01, 93.99, 95.99] * 20):
            sec += 20
            d, m = evaluate(cfg, at(s, sec, battery_soc=Reading(soc, sec)), m)
            self.assertFalse(m.full_battery_active)

    def test_reserve_hysteresis_wobble_never_restarts_below_37(self):
        cfg = Config(reserve_pct=35, start_delay_s=0)
        s = self.charging()
        _, m = evaluate(cfg, replace(s, battery_soc=Reading(35, 1000)))
        for i, soc in enumerate([35.01, 34.99, 36.99] * 30):
            sec = 1020 + i * 20
            d, m = evaluate(cfg, at(s, sec, battery_soc=Reading(soc, sec)), m)
            self.assertEqual(d.reason, "battery_reserve")
        sec += 20
        d, m = evaluate(cfg, at(s, sec, battery_soc=Reading(37, sec)), m)
        self.assertFalse(m.reserve_blocked)
        self.assertNotEqual(d.action, Action.STOP)

    def test_full_mode_does_not_override_off_external_unplug_or_error(self):
        cfg = Config(full_battery_soc_pct=96, start_delay_s=0)
        s = self.charging()
        for change in (
            replace(s, mode=Mode.OFF),
            replace(s, owner="external"),
            replace(s, charger=replace(s.charger, connected=False)),
            replace(s, charger=replace(s.charger, error=True)),
        ):
            d, _ = evaluate(cfg, change)
            self.assertNotIn(d.action, (Action.START, Action.SET_CURRENT))

    def test_full_soc_missing_preserves_latch_but_no_increase(self):
        cfg = Config(full_battery_soc_pct=96)
        s = self.charging()
        _, m = evaluate(cfg, s)
        d, m = evaluate(cfg, at(s, 5000, battery_soc=None), m)
        self.assertTrue(m.full_battery_active)
        self.assertEqual(d.action, Action.NOOP)

    def test_manual_target_and_bad_meter_outrank_missing_battery_soc(self):
        s = replace(
            self.charging(),
            mode=Mode.MANUAL,
            manual_session_valid=True,
            target_kwh=1,
            delivered_kwh=1,
            battery_soc=None,
        )
        self.assertEqual(evaluate(Config(reserve_pct=35), s)[0].reason, "energy_target_reached")
        s = replace(s, manual_session_valid=False)
        self.assertEqual(evaluate(Config(reserve_pct=35), s)[0].reason, "manual_session_invalid")

    def test_full_config_rejects_overlap_or_no_hysteresis(self):
        for args in (
            {"full_battery_soc_pct": 101},
            {"full_battery_soc_pct": 96, "full_battery_release_gap_pct": 0},
            {"full_battery_soc_pct": 96, "reserve_pct": 93},
        ):
            with self.assertRaises(ValueError):
                Config(**args)

    def test_old_replay_is_evaluated_under_old_policy_not_relabelled(self):
        s = legacy.Snapshot(
            1000,
            legacy.Mode.PV,
            legacy.Charger(1000, True, True, 6, 1, 230, 16, 16),
            owner="carcharge",
            reconciled=True,
        )
        m = legacy.Memory(invalid_since=800, mode=legacy.Mode.PV)
        cfg = legacy.Config()
        d, _ = legacy.evaluate(cfg, s, m)
        r = {
            "schema": 1,
            "config": asdict(cfg),
            "snapshot": asdict(s),
            "memory_before": asdict(m),
            "decision": asdict(d),
        }
        self.assertEqual(d.action, legacy.Action.STOP)
        self.assertTrue(replay([r])[0]["matches"])

    def test_adjacent_current_targets_need_40_seconds_stability(self):
        cfg = Config(current_change_delay_s=40)
        s = self.charging()
        m = Memory()
        for i in range(90):
            sec = 1000 + i * 20
            watts = 200 if i % 2 else 430  # 10/11 A on one phase, including 200 W margin
            d, m = evaluate(cfg, at(s, sec, grid_export_w=Reading(watts, sec)), m)
            self.assertNotEqual(d.action, Action.SET_CURRENT)
        sec += 20
        for dt in (0, 20, 40):
            d, m = evaluate(cfg, at(s, sec + dt, grid_export_w=Reading(430, sec + dt)), m)
        self.assertEqual((d.action, d.current_a), (Action.SET_CURRENT, 11))

    def test_missing_data_cancels_pending_current_increase(self):
        cfg = Config(current_change_delay_s=40)
        s = self.charging()
        _, m = evaluate(cfg, replace(s, grid_export_w=Reading(430, 1000)))
        d, m = evaluate(cfg, at(s, 1020, grid_export_w=None), m)
        self.assertEqual(d.action, Action.NOOP)
        d, m = evaluate(cfg, at(s, 1500, grid_export_w=Reading(430, 1500)), m)
        self.assertEqual(d.next_check_at, 1540)

    def test_cable_limit_does_not_wait_for_current_stability(self):
        s = self.charging()
        s = replace(s, charger=replace(s.charger, cable_limit_a=6))
        d, _ = evaluate(Config(current_change_delay_s=40), s)
        self.assertEqual((d.action, d.current_a), (Action.SET_CURRENT, 6))
