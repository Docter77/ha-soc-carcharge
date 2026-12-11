import unittest
from dataclasses import replace
from carcharge_core.policy import Action, Config, Memory, Mode, Reading, evaluate
from carcharge_core.observer import Observer
from carcharge_core.session import EnergySession
from test_policy import sample, at
from tools.demo import run


class ReplayTests(unittest.TestCase):
    def test_pv_cloud_complete_trace(self):
        rows = run()
        self.assertEqual(
            [x["decision"]["action"] for x in rows],
            [
                Action.WAIT,
                Action.WAIT,
                Action.SET_CURRENT,
                Action.START,
                Action.NOOP,
                Action.WAIT,
                Action.STOP,
                Action.WAIT,
                Action.BLOCK,
            ],
        )
        self.assertFalse(rows[1]["evaluated"])

    def test_manual_full_session_with_duplicates_and_target_stop(self):
        meter = EnergySession.start("example-session", Reading(100, 0), 0)
        m = Memory()
        decisions = []
        for sec, total in ((0, 100), (600, 101), (600, 101), (1200, 102)):
            meter = meter.observe(Reading(total, sec), sec, 11000)
            s = sample(
                now=sec,
                mode=Mode.MANUAL,
                owner="carcharge",
                target_kwh=2,
                delivered_kwh=meter.delivered_kwh,
                manual_session_valid=meter.fault is None,
            )
            s = replace(s, charger=replace(s.charger, allowed=True))
            d, m = evaluate(Config(), s, m)
            decisions.append(d.action)
        self.assertEqual(decisions, [Action.NOOP, Action.NOOP, Action.NOOP, Action.STOP])
        self.assertEqual(meter.delivered_kwh, 2)

    def test_mode_change_does_not_extend_invalid_data_grace(self):
        s = sample(owner="carcharge")
        s = replace(s, charger=replace(s.charger, observed_at=900))
        _, m = evaluate(Config(), s)
        s = at(s, 1120, mode=Mode.MANUAL, manual_session_valid=False)
        self.assertEqual(evaluate(Config(), s, m)[0].action, Action.STOP)

    def test_unknown_timestamp_keeps_state_without_crashing_observer(self):
        for stamp in (None, float("nan"), "unknown"):
            o = Observer(Config())
            r = o.observe(sample(grid_export_w=Reading(3000, stamp)))
            self.assertEqual(r.decision.action, Action.NOOP)

    def test_bad_now_latches_in_observer(self):
        o = Observer(Config())
        r = o.observe(sample(now=float("nan")))
        self.assertEqual(r.decision.action, Action.BLOCK)
        self.assertEqual(o.observe(sample()).decision.action, Action.BLOCK)

    def test_corrupt_persisted_session_rejected(self):
        for value in (float("nan"), -1, True, "0"):
            with self.assertRaises(ValueError):
                EnergySession("s", 100, 0, delivered_kwh=value)

    def test_safety_flags_require_explicit_booleans(self):
        for kwargs in (
            {"reconciled": "true"},
            {"reconciled": 1},
            {"restore_pending": None},
            {"has_battery": None},
            {"has_battery": "off"},
        ):
            with self.subTest(kwargs=kwargs):
                self.assertEqual(evaluate(Config(start_delay_s=0), sample(**kwargs))[0].action, Action.BLOCK)

    def test_corrupt_rule_memory_rejected(self):
        for kwargs in ({"last_now": float("nan")}, {"invalid_since": -1}, {"clock_fault": "false"}):
            with self.assertRaises(ValueError):
                Memory(**kwargs)


if __name__ == "__main__":
    unittest.main()
