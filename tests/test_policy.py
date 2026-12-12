import math
import random
import unittest
from dataclasses import replace

from carcharge_core.policy import Action, Charger, Config, Memory, Mode, Reading, Snapshot, evaluate


def sample(now=1000, **changes):
    c = Charger(now, True, False, 6, 1, 230, 16, 16)
    s = Snapshot(now, Mode.PV, c, Reading(3000, now), Reading(0, now), reconciled=True)
    return replace(s, **changes)


def at(s, now, **changes):
    updates = {"now": now, "charger": replace(s.charger, observed_at=now)}
    for key in ("grid_export_w", "ev_power_w", "battery_discharge_w", "battery_soc"):
        r = getattr(s, key)
        if r is not None:
            updates[key] = replace(r, observed_at=now)
    return replace(s, **(updates | changes))


class PolicyTests(unittest.TestCase):
    def test_requires_startup_reconciliation(self):
        self.assertEqual(evaluate(Config(), sample(reconciled=False))[0].reason, "restart_reconciliation_required")

    def test_surplus_must_be_continuous_then_current_before_start(self):
        cfg = Config()
        s = sample()
        d, m = evaluate(cfg, s)
        self.assertEqual((d.action, d.next_check_at), (Action.WAIT, 1060))
        d, m = evaluate(cfg, at(s, 1059), m)
        self.assertEqual(d.action, Action.WAIT)
        d, m = evaluate(cfg, at(s, 1060), m)
        self.assertEqual((d.action, d.current_a), (Action.SET_CURRENT, 12))
        ready = at(s, 1065)
        ready = replace(ready, charger=replace(ready.charger, current_a=12))
        self.assertEqual(evaluate(cfg, ready, m)[0].action, Action.START)

    def test_shortage_resets_start_delay(self):
        cfg = Config()
        s = sample()
        _, m = evaluate(cfg, s)
        _, m = evaluate(cfg, at(s, 1040, grid_export_w=Reading(0, 1040)), m)
        d, _ = evaluate(cfg, at(s, 1060), m)
        self.assertEqual(d.next_check_at, 1120)

    def test_external_owner_never_gets_any_command(self):
        for mode in Mode:
            d, _ = evaluate(Config(), sample(mode=mode, owner="external"))
            self.assertEqual(d.action, Action.BLOCK)

    def test_running_unowned_charge_cannot_be_adopted_implicitly(self):
        s = sample()
        self.assertEqual(
            evaluate(Config(), replace(s, charger=replace(s.charger, allowed=True)))[0].reason,
            "running_charge_not_owned",
        )

    def test_restore_pending_blocks_even_new_manual_start(self):
        d, _ = evaluate(Config(), sample(mode=Mode.MANUAL, restore_pending=True))
        self.assertEqual(d.reason, "restore_pending")

    def test_disable_only_stops_own_charge(self):
        self.assertEqual(evaluate(Config(), sample(mode=Mode.OFF, owner="carcharge"))[0].action, Action.STOP)
        self.assertEqual(evaluate(Config(), sample(mode=Mode.OFF))[0].action, Action.BLOCK)

    def test_bad_feedback_grace_then_stop_intent(self):
        s = sample(owner="carcharge")
        s = replace(s, charger=replace(s.charger, observed_at=900, allowed=True))
        d, m = evaluate(Config(), s)
        self.assertEqual((d.action, d.next_check_at), (Action.BLOCK, 1120))
        d, m = evaluate(Config(), replace(s, now=1119), m)
        self.assertEqual(d.action, Action.BLOCK)
        d, _ = evaluate(Config(), replace(s, now=1120), m)
        self.assertEqual(d.action, Action.STOP)
        self.assertTrue(d.reason.endswith("stop_unconfirmed"))

    def test_invalid_inputs_never_create_charge_intent(self):
        for value in (None, float("nan"), float("inf"), -float("inf"), True, "3000"):
            with self.subTest(value=value):
                s = sample(grid_export_w=Reading(value, 1000))
                self.assertEqual(evaluate(Config(start_delay_s=0), s)[0].action, Action.NOOP)

    def test_restored_or_future_power_is_not_fresh(self):
        for r in (Reading(3000, 1001), Reading(3000, 1000, True), Reading(3000, 939)):
            self.assertEqual(evaluate(Config(start_delay_s=0), sample(grid_export_w=r))[0].action, Action.NOOP)

    def test_power_sources_must_align(self):
        d, _ = evaluate(Config(start_delay_s=0), sample(grid_export_w=Reading(3000, 980)))
        self.assertEqual(d.reason, "power_samples_not_aligned_held")

    def test_constant_values_with_fresh_source_timestamp_are_valid(self):
        s = sample()
        _, m = evaluate(Config(), s)
        d, _ = evaluate(Config(), at(s, 1060), m)
        self.assertEqual(d.action, Action.SET_CURRENT)

    def test_battery_discharge_is_not_solar_surplus(self):
        s = sample(has_battery=True, battery_discharge_w=Reading(2800, 1000))
        d, _ = evaluate(Config(start_delay_s=0), s)
        self.assertEqual((d.action, d.available_w), (Action.WAIT, 0))

    def test_battery_charging_is_not_reclaimed_implicitly(self):
        s = sample(has_battery=True, battery_discharge_w=Reading(-2000, 1000))
        self.assertEqual(evaluate(Config(start_delay_s=0), s)[0].available_w, 2800)

    def test_missing_battery_power_blocks_pv(self):
        self.assertEqual(evaluate(Config(), sample(has_battery=True))[0].reason, "battery_power_invalid_held")

    def test_reserve_threshold_and_hysteresis(self):
        cfg = Config(reserve_pct=30, start_delay_s=0)
        s = sample(
            has_battery=True, battery_discharge_w=Reading(0, 1000), battery_soc=Reading(30, 1000), owner="carcharge"
        )
        d, m = evaluate(cfg, s)
        self.assertEqual(d.action, Action.STOP)
        d, m = evaluate(cfg, at(s, 1010, battery_soc=Reading(31.99, 1010)), m)
        self.assertEqual(d.reason, "battery_reserve")
        d, _ = evaluate(cfg, at(s, 1020, battery_soc=Reading(32, 1020)), m)
        self.assertEqual(d.action, Action.SET_CURRENT)

    def test_three_phase_conversion_and_caps(self):
        s = sample(grid_export_w=Reading(10000, 1000))
        s = replace(s, charger=replace(s.charger, phases=3, voltage_sum_v=690, cable_limit_a=10))
        d, _ = evaluate(Config(start_delay_s=0), s)
        self.assertEqual(d.current_a, 10)

    def test_ev_power_added_once(self):
        s = sample(owner="carcharge", ev_power_w=Reading(2300, 1000), grid_export_w=Reading(0, 1000))
        s = replace(s, charger=replace(s.charger, allowed=True, current_a=10))
        d, _ = evaluate(Config(), s)
        self.assertEqual((d.available_w, d.current_a), (2100, 9))

    def test_cloud_grace_expires(self):
        s = sample(owner="carcharge", grid_export_w=Reading(-2300, 1000), ev_power_w=Reading(2300, 1000))
        s = replace(s, charger=replace(s.charger, allowed=True, current_a=10))
        d, m = evaluate(Config(), s)
        self.assertEqual((d.reason, d.next_check_at), ("cloud_grace", 1060))
        self.assertEqual(evaluate(Config(), at(s, 1060), m)[0].action, Action.STOP)

    def test_cloud_recovery_clears_stop_deadline(self):
        s = sample(owner="carcharge", grid_export_w=Reading(0, 1000))
        s = replace(s, charger=replace(s.charger, allowed=True))
        _, m = evaluate(Config(), s)
        _, m = evaluate(Config(), at(s, 1030, grid_export_w=Reading(3000, 1030)), m)
        d, _ = evaluate(Config(), at(s, 1060), m)
        self.assertEqual(d.next_check_at, 1120)

    def test_hardware_reduction_applies_during_cloud_grace(self):
        s = sample(owner="carcharge", grid_export_w=Reading(0, 1000))
        s = replace(s, charger=replace(s.charger, allowed=True, current_a=16, cable_limit_a=10))
        d, _ = evaluate(Config(), s)
        self.assertEqual((d.action, d.current_a), (Action.SET_CURRENT, 10))

    def test_manual_kwh_completion_uses_meter_not_soc(self):
        s = sample(
            mode=Mode.MANUAL,
            owner="carcharge",
            manual_session_valid=True,
            target_kwh=5,
            delivered_kwh=5,
            manual_current_a=10,
        )
        d, _ = evaluate(Config(), s)
        self.assertEqual((d.action, d.reason), (Action.STOP, "energy_target_reached"))

    def test_manual_can_use_grid_without_pv_data(self):
        s = sample(
            mode=Mode.MANUAL,
            manual_session_valid=True,
            target_kwh=5,
            delivered_kwh=0,
            grid_export_w=None,
            ev_power_w=None,
        )
        self.assertEqual(evaluate(Config(), s)[0].action, Action.START)

    def test_manual_bad_session_is_not_zero(self):
        s = sample(mode=Mode.MANUAL, manual_session_valid=True, target_kwh=5, delivered_kwh=None)
        self.assertEqual(evaluate(Config(), s)[0].reason, "manual_session_invalid")

    def test_charger_error_stops_only_owned(self):
        s = sample(owner="carcharge")
        s = replace(s, charger=replace(s.charger, error=True))
        self.assertEqual(evaluate(Config(), s)[0].action, Action.STOP)

    def test_unplug_discards_timers(self):
        s = sample()
        _, m = evaluate(Config(), s)
        s = replace(s, charger=replace(s.charger, connected=False))
        d, m = evaluate(Config(), at(s, 1030), m)
        self.assertEqual(d.reason, "unplugged")
        self.assertIsNone(m.qualifies_since)

    def test_clock_rollback_requires_reconciliation(self):
        d, m = evaluate(Config(), sample(now=900), Memory(last_now=1000))
        self.assertEqual(d.reason, "clock_invalid_reconcile_required")
        self.assertTrue(m.clock_fault)
        self.assertEqual(evaluate(Config(), sample(now=1100), m)[0].action, Action.BLOCK)

    def test_invalid_configuration_rejected(self):
        for kwargs in (
            {"max_current_a": 5},
            {"max_current_a": True},
            {"min_current_a": 16, "max_current_a": 10},
            {"start_delay_s": -1},
            {"margin_w": math.nan},
            {"reserve_pct": 100},
            {"power_max_age_s": 0},
        ):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                Config(**kwargs)

    def test_randomized_current_bounds_and_budget(self):
        rng = random.Random(631)
        cfg = Config(start_delay_s=0)
        for _ in range(5000):
            phases = rng.choice((1, 3))
            volts = rng.uniform(180, 260) * phases
            cable = rng.randrange(6, 33)
            hw = rng.randrange(6, 33)
            s = sample(grid_export_w=Reading(rng.uniform(-10000, 20000), 1000))
            s = replace(
                s,
                charger=replace(
                    s.charger, phases=phases, voltage_sum_v=volts, cable_limit_a=cable, hardware_limit_a=hw
                ),
            )
            d, _ = evaluate(cfg, s)
            if d.action in (Action.START, Action.SET_CURRENT):
                self.assertLessEqual(d.current_a, min(16, cable, hw))
                self.assertGreaterEqual(d.current_a, 6)
                self.assertLessEqual(d.current_a * volts, d.available_w + 1e-8)

    def test_external_interruption_resets_start_qualification(self):
        s = sample()
        _, m = evaluate(Config(), s)
        _, m = evaluate(Config(), at(s, 1040, owner="external"), m)
        d, _ = evaluate(Config(), at(s, 1060), m)
        self.assertEqual(d.next_check_at, 1120)


if __name__ == "__main__":
    unittest.main()


class CurrentPreferenceDelayTests(unittest.TestCase):
    def test_increase_and_decrease_wait_30_seconds_without_masking_hardware_limit(self):
        cfg=Config(max_current_a=16,current_change_delay_s=30)
        for actual,requested in [(8,12),(12,8)]:
            c=Charger(1000,True,True,actual,1,230,16,16)
            snap=Snapshot(1000,Mode.MANUAL_DIRECT,c,ev_power_w=Reading(actual*230,1000),manual_current_a=requested,user_current_limit_a=requested,owner='carcharge',reconciled=True)
            d,m=evaluate(cfg,snap)
            self.assertEqual(d.reason,'current_stabilizing')
            d,m=evaluate(cfg,at(snap,1029),m)
            self.assertEqual(d.reason,'current_stabilizing')
            d,m=evaluate(cfg,at(snap,1030),m)
            self.assertEqual(d.current_a,requested)
            self.assertEqual(d.action,Action.SET_CURRENT)
        limited=replace(snap,charger=replace(c,hardware_limit_a=6))
        self.assertEqual(evaluate(cfg,limited)[0].reason,'hardware_limit')
