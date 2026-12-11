"""Representative days stay in the standard regression suite; full matrix via CLI."""

import unittest
from tools.day_scenarios import DAYS, run_day


class DayScenarioTests(unittest.TestCase):
    def test_sun_and_loads_resume_after_phases(self):
        r = run_day(next(d for d in DAYS if d.name == "summer_clear"))
        self.assertGreater(r["ev_kwh"], 5)
        self.assertGreater(r["phase_changes"], 0)

    def test_small_pv_and_outage(self):
        for name in ("small_pv", "two_hour_outage"):
            with self.subTest(name=name):
                r = run_day(next(d for d in DAYS if d.name == name))
                self.assertTrue(r["passed"])
                self.assertGreater(r["ev_kwh"], 0)
