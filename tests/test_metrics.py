import unittest
from dataclasses import replace
from carcharge_core.metrics import PowerMetrics
from carcharge_core.policy import Config, Snapshot, Charger, Reading, Mode


class MetricsTests(unittest.TestCase):
    def test_no_ownership_or_mode_requirement_and_hold_on_missing_inputs(self):
        cfg = Config(reserve_pct=80)
        s = Snapshot(
            1000,
            Mode.MANUAL_DIRECT,
            Charger(1000, True, True, 10, 3, 690, 16, 16),
            Reading(-8000, 1000),
            Reading(6300, 1000),
            owner="none",
            reconciled=True,
        )
        metrics = PowerMetrics()
        data = metrics.update(s, cfg)
        self.assertEqual(data["surplus_fast_w"], -1700)
        self.assertEqual(data["surplus_slow_w"], -1700)
        held = metrics.update(replace(s, now=1020, grid_export_w=None), cfg)
        self.assertTrue(held["calculation_held"])
        self.assertEqual(held["surplus_fast_w"], -1700)
        resumed = metrics.update(
            replace(s, now=1030, grid_export_w=Reading(500, 1030), ev_power_w=Reading(0, 1030)), cfg
        )
        self.assertFalse(resumed["calculation_held"])
        self.assertEqual(resumed["surplus_fast_w"], 500)
