import unittest
from dataclasses import replace
from carcharge_core.policy import Action, Config, Reading
from carcharge_core.observer import Observer
from test_policy import sample, at


class ObserverTests(unittest.TestCase):
    def test_full_battery_soc_expiry_is_scheduled_without_reserve(self):
        from carcharge_core.observer import next_deadline
        from carcharge_core.policy import Decision
        s = sample(now=1000, battery_soc=Reading(97, 950), has_battery=True)
        cfg = Config(full_battery_soc_pct=96, charger_max_age_s=120)
        self.assertAlmostEqual(next_deadline(s, cfg, Decision(Action.NOOP, 'charging')), 1010.001)

    def test_identical_telemetry_does_not_evaluate_every_second(self):
        observer = Observer(Config())
        s = sample()
        for t in range(1000, 1060):
            observer.observe(at(s, t))
        self.assertEqual((observer.events, observer.evaluations), (60, 1))
        self.assertEqual(observer.observe(at(s, 1060)).decision.action, Action.SET_CURRENT)
        self.assertEqual(observer.evaluations, 2)

    def test_value_change_evaluated_immediately(self):
        o = Observer(Config())
        s = sample()
        o.observe(s)
        r = o.observe(at(s, 1001, grid_export_w=Reading(0, 1001)))
        self.assertTrue(r.evaluated)
        self.assertEqual(r.decision.reason, "insufficient_surplus")

    def test_silence_reaches_expiry_then_grace_stop_without_poll(self):
        o = Observer(Config())
        s = sample(owner="carcharge")
        s = replace(s, charger=replace(s.charger, allowed=True))
        r = o.observe(s)
        self.assertAlmostEqual(r.next_check_at, 1020.001)
        r = o.observe(replace(s, now=r.next_check_at))
        self.assertEqual(r.decision.reason, "charger_feedback_invalid")
        # Next power expiry, followed by the remaining data grace deadline.
        r = o.observe(replace(s, now=r.next_check_at))
        r = o.observe(replace(s, now=r.next_check_at))
        self.assertEqual(r.decision.action, Action.STOP)
        self.assertIsNone(r.next_check_at)

    def test_rollback_after_duplicate_latches(self):
        o = Observer(Config())
        s = sample()
        o.observe(s)
        o.observe(at(s, 1010))
        self.assertEqual(o.evaluations, 1)
        r = o.observe(at(s, 1009))
        self.assertEqual(r.decision.reason, "clock_invalid_reconcile_required")

    def test_skew_change_is_not_suppressed(self):
        o = Observer(Config())
        s = sample()
        o.observe(s)
        r = o.observe(at(s, 1020, grid_export_w=s.grid_export_w))
        self.assertTrue(r.evaluated)
        self.assertEqual(r.decision.reason, "power_samples_not_aligned_held")

    def test_equal_but_invalid_boolean_does_not_reuse_start_recommendation(self):
        o = Observer(Config(start_delay_s=0))
        s = sample(grid_export_w=Reading(1580, 1000))
        self.assertEqual(o.observe(s).decision.action, Action.START)
        r = o.observe(at(s, 1001, reconciled=1))
        self.assertTrue(r.evaluated)
        self.assertEqual(r.decision.action, Action.BLOCK)

    def test_float_manual_current_does_not_reuse_valid_integer(self):
        from carcharge_core.policy import Mode

        o = Observer(Config())
        s = sample(mode=Mode.MANUAL, manual_current_a=6, target_kwh=1, delivered_kwh=0, manual_session_valid=True)
        self.assertEqual(o.observe(s).decision.action, Action.START)
        r = o.observe(at(s, 1001, manual_current_a=6.0))
        self.assertEqual(r.decision.reason, "manual_current_invalid")


if __name__ == "__main__":
    unittest.main()
