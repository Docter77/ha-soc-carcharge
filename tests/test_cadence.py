"""20-second source cadence: tolerance is not a new polling loop or decision delay."""

import unittest
from dataclasses import replace

from carcharge_core.observer import Observer
from carcharge_core.policy import Config, Reading, evaluate
from test_policy import sample


class CadenceTests(unittest.TestCase):
    def test_alignment_boundary(self):
        cfg = Config(power_max_skew_s=40)
        for skew in [0, 10, 20, 39.999, 40]:
            d, _ = evaluate(cfg, sample(grid_export_w=Reading(3000, 1000-skew)))
            self.assertNotEqual(d.reason, "power_samples_not_aligned_held")
        d, _ = evaluate(cfg, sample(grid_export_w=Reading(3000, 959.999)))
        self.assertEqual(d.reason, "power_samples_not_aligned_held")

    def test_alignment_does_not_override_source_age(self):
        d, _ = evaluate(Config(power_max_skew_s=40), sample(grid_export_w=Reading(3000, 939)))
        self.assertEqual(d.reason, "power_data_invalid_held")

    def test_alignment_does_not_override_charger_feedback(self):
        s = sample()
        s = replace(s, charger=replace(s.charger, observed_at=979))
        d, _ = evaluate(Config(power_max_skew_s=40), s)
        self.assertEqual(d.reason, "charger_feedback_invalid")

    def test_regular_20_second_sources_and_5_second_feedback(self):
        observer = Observer(Config(power_max_skew_s=40))
        for elapsed in range(0, 3600, 5):
            now = 1000 + elapsed
            measured = 1000 + (elapsed // 20) * 20
            s = sample(now=now, grid_export_w=Reading(3000, measured),
                       battery_discharge_w=Reading(0, measured), has_battery=True)
            d = observer.observe(s).decision
            self.assertNotIn(d.reason, ["power_samples_not_aligned_held", "power_data_invalid_held", "battery_power_invalid"])

    def test_no_extra_40_second_decision_delay(self):
        d, _ = evaluate(Config(power_max_skew_s=40, start_delay_s=0), sample())
        self.assertEqual(d.action.value, "set_current")
        self.assertEqual(d.current_a, 12)


if __name__ == "__main__":
    unittest.main()

