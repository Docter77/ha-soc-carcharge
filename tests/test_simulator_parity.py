"""Compare browser decision/memory with the canonical Python core, offline."""
import json
import random
import subprocess
import unittest
from dataclasses import asdict, replace
from pathlib import Path
from carcharge_core.policy import Charger, Config, Memory, Reading, Snapshot, evaluate


class BrowserParity(unittest.TestCase):
    def test_seeded_boundaries_and_sequential_policy(self):
        rng = random.Random(61206)
        cases, expected = [], []
        old = Memory()
        for i in range(5000):
            now = float(i * 5 + 100)
            cfg = Config(reserve_pct=rng.choice([None, 30]), max_current_a=rng.choice([6, 10, 16]),
                         full_battery_soc_pct=rng.choice([None, 96]), power_max_skew_s=40,
                         current_change_delay_s=rng.choice([0,40]))
            stamp = now - rng.choice([0, 0, 0, 20, 21, 60, 61])
            c = Charger(stamp, rng.choice([True, True, False, None]), rng.choice([True, False]),
                        rng.choice([6, 10, 16]), rng.choice([1, 3]), 690, 16, 16,
                        error=rng.choice([False, False, True]))
            c = replace(c, voltage_sum_v=c.phases * 230)
            s = Snapshot(now, rng.choice(['pv', 'manual_kwh', 'off']), c,
                         Reading(rng.choice([-10000, 0, 1379, 4140, 8000, 20000]), stamp),
                         Reading(rng.choice([0, 1380, 6900, 11040]), stamp),
                         Reading(rng.choice([-1000, 0, 3000]), stamp),
                         has_battery=True, battery_soc=Reading(rng.choice([29, 30, 31, 32, 60, 93.9, 94, 94.1, 95.9, 96, 96.1, 100]), stamp),
                         manual_current_a=rng.choice([6, 10, 16]), target_kwh=1,
                         delivered_kwh=rng.choice([0, 0.999, 1, 1.1]), manual_session_valid=True,
                         owner=rng.choice(['carcharge', 'carcharge', 'none', 'external']),
                         reconciled=rng.choice([True, True, True, False]))
            if i % 11 == 0:
                s = replace(s, grid_export_w=None)
            if i % 13 == 0:
                s = replace(s, ev_power_w=Reading(0, now + 1))
            if i % 17 == 0:
                s = replace(s, restore_pending=True)
            if i % 19 == 0:
                s = replace(s, battery_soc=Reading(50, stamp, True))
            if i % 23 == 0:
                s = replace(s, manual_session_valid=False)
            if i % 29 == 0:
                s = replace(s, now=1)
            if i % 10 == 0:
                old = Memory()
            decision, after = evaluate(cfg, s, old)
            cases.append({'config': asdict(cfg), 'snapshot': asdict(s), 'memory_before': asdict(old)})
            expected.append([asdict(decision), asdict(after)])
            old = after
        root = Path(__file__).resolve().parents[1]
        result = subprocess.run(['node', str(root / 'tools/simulator-parity.mjs')],
                                input=json.dumps(cases), text=True, capture_output=True, check=True)
        actual = json.loads(result.stdout)
        self.assertEqual(len(actual), 5000)
        for index, (got, want) in enumerate(zip(actual, expected)):
            self.assertEqual(got, want, f'Policy/memory mismatch at {index}')
