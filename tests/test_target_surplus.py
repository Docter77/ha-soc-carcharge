"""Physical balance, target transitions, filter cadence and independent hysteresis."""

from dataclasses import replace, asdict
import json
import math
from pathlib import Path
import random
import subprocess
import unittest
from carcharge_core.target import curve, smooth, surplus
from carcharge_core.current import soc_stages, current_target
from carcharge_core.policy import Config, Snapshot, Charger, Reading, Memory, evaluate
from carcharge_core.observer import Observer


def snap(t=100, soc=70, target=70, raw=2000, allowed=False, battery=-500):
    c = Charger(t, True, allowed, 6, 1, 230, 16, 16)
    ev = 1380 if allowed else 0
    return Snapshot(
        t,
        "pv",
        c,
        Reading(raw - ev + battery, t),
        Reading(ev, t),
        Reading(battery, t),
        True,
        Reading(soc, t),
        owner="carcharge",
        reconciled=True,
        battery_target_soc=Reading(target, t),
        target_source_configured=True,
    )


class TargetTests(unittest.TestCase):
    def test_energy_identity_5000_physical_plants(self):
        rng = random.Random(137)
        for _ in range(5000):
            pv, house, ev, bat = [
                rng.uniform(0, 20000),
                rng.uniform(0, 10000),
                rng.uniform(0, 11040),
                rng.uniform(-6000, 6000),
            ]
            export = pv + bat - house - ev
            self.assertAlmostEqual(surplus(export, ev, bat), pv - house, places=8)
            eff = 0.94
            dc = bat / eff if bat >= 0 else bat * eff
            self.assertAlmostEqual(surplus(export, ev, dc, True, eff), pv - house, places=8)

    def test_no_double_count_ev_or_battery(self):
        self.assertEqual(surplus(500, 1000, -2000), 3500)
        self.assertEqual(surplus(500, 1000, 2000), -500)
        self.assertEqual(surplus(-500, 1000, 0), 500)

    def test_anchors_and_offset(self):
        for target in (30, 50, 70, 85):
            c = curve(target, target, minimum=5)
            self.assertEqual((c["pv_on_w"], c["pv_off_w"]), (1900, 1200))
        self.assertEqual(curve(70, 60, 10), curve(70, 70, 0))
        self.assertGreater(curve(70, 70, 10)["pv_on_w"], curve(70, 70, -10)["pv_on_w"])

    def test_curve_order_monotonic_and_limits(self):
        for minimum in (0, 5, 10, 20, 30):
            for target in (0, 30, 50, 70, 85, 100, 120):
                previous = (float("inf"), float("inf"))
                for i in range(201):
                    c = curve(i / 2, target, minimum=minimum)
                    pair = c["pv_on_w"], c["pv_off_w"]
                    self.assertGreater(pair[0], pair[1])
                    # The explicit minimum-SOC protection is independent from interpolation.
                    if i / 2 > minimum + 5.5:
                        self.assertLessEqual(pair[0], previous[0])
                        self.assertLessEqual(pair[1], previous[1])
                    previous = pair
        self.assertTrue(curve(90, 110)["target_unreachable"])
        self.assertEqual(curve(90, 110)["pv_on_w"], 5000)
        self.assertTrue(curve(90, 95, 20)["target_clamped"])

    def test_hysteresis_feedback(self):
        cfg = Config(target_enabled=True, start_delay_s=0, stop_delay_s=0)
        d, m = evaluate(cfg, snap(raw=1600, allowed=False))
        self.assertEqual(d.reason, "insufficient_surplus")
        d, m = evaluate(cfg, snap(raw=1600, allowed=True))
        self.assertNotEqual(d.action, "stop")
        d, m = evaluate(cfg, snap(raw=1199, allowed=True))
        self.assertEqual(d.action, "stop")
        d, m = evaluate(
            cfg, replace(snap(raw=1200, allowed=True), charger=replace(snap().charger, allowed=True, current_a=16))
        )
        self.assertEqual(d.reason, "soc_target_hold_minimum")
        self.assertEqual(d.current_a, 6)
        d, m = evaluate(cfg, snap(raw=1900, allowed=False))
        self.assertIn(d.action, ("start", "set_current"))

    def test_dynamic_target_change_drives_thresholds(self):
        cfg = Config(target_enabled=True, start_delay_s=0, stop_delay_s=0)
        _, low = evaluate(cfg, snap(target=50, raw=1600))
        d, high = evaluate(cfg, snap(t=120, target=85, raw=1600), low)
        self.assertGreater(high.pv_on_w, low.pv_on_w)
        self.assertEqual(d.reason, "insufficient_surplus")

    def test_target_missing_never_falls_back_or_stops(self):
        cfg = Config(target_enabled=True, stop_delay_s=0)
        _, m = evaluate(cfg, snap(allowed=True, raw=4000))
        for t in (120, 240, 7400):
            d, m = evaluate(cfg, replace(snap(t, allowed=True), battery_target_soc=None), m)
            self.assertEqual(d.action, "unchanged")
            self.assertEqual(d.available_w, 3800)
        self.assertTrue(d.reason.endswith("held_notice"))

    def test_fast_current_and_slow_gate(self):
        cfg = Config(target_enabled=True, surplus_fast_tau_s=20, surplus_slow_tau_s=90, start_delay_s=0)
        _, m = evaluate(cfg, snap(raw=5000, allowed=True))
        d, m = evaluate(cfg, snap(120, raw=0, allowed=True), m)
        self.assertLess(m.surplus_fast_w, m.surplus_slow_w)
        self.assertGreater(m.surplus_slow_w, m.pv_off_w)
        self.assertNotEqual(d.action, "stop")
        self.assertEqual(d.current_a, max(6, math.floor((m.surplus_fast_w - 200) / 230)))

    def test_cadence_equivalence(self):
        for tau in (20, 90):
            results = []
            for step in (5, 10, 20):
                v = 0
                for _ in range(120 // step):
                    v = smooth(v, 5000, step, tau)
                results.append(v)
            self.assertLess(max(results) - min(results), 1e-8)

    def test_duplicates_do_not_smooth_but_fresh_equal_packets_do(self):
        o = Observer(Config(target_enabled=True, surplus_fast_tau_s=20, surplus_slow_tau_s=90))
        o.observe(snap(raw=0))
        o.observe(snap(120, raw=5000))
        old = o.memory.surplus_slow_w
        o.observe(replace(snap(120, raw=5000), now=121))
        self.assertEqual(o.memory.surplus_slow_w, old)
        o.observe(snap(140, raw=5000))
        self.assertGreater(o.memory.surplus_slow_w, old)

    def test_two_hour_gap_hold_and_rebase(self):
        cfg = Config(target_enabled=True, surplus_fast_tau_s=20, surplus_slow_tau_s=90)
        _, m = evaluate(cfg, snap(allowed=True, raw=5000))
        for t in range(120, 7340, 20):
            d, m = evaluate(cfg, replace(snap(t, allowed=True), grid_export_w=None), m)
            self.assertEqual(d.action, "unchanged")
            self.assertEqual(m.surplus_slow_w, 5000)
        d, m = evaluate(cfg, snap(7340, allowed=True, raw=1000), m)
        self.assertEqual(m.surplus_slow_w, 1000)

    def test_full_battery_and_unreachable_target(self):
        cfg = Config(target_enabled=True, full_battery_soc_pct=96, start_delay_s=0)
        d, m = evaluate(cfg, snap(soc=96, raw=0, target=110))
        self.assertEqual(d.action, "start")
        self.assertEqual(d.current_a, 6)
        self.assertEqual(m.pv_on_w, 5000)

    def test_model_parity_dynamic_2000(self):
        rng = random.Random(42)
        cases = []
        expected = []
        m = Memory()
        for i in range(2000):
            cfg = Config(
                target_enabled=True,
                surplus_fast_tau_s=20,
                surplus_slow_tau_s=90,
                soc_current_enabled=bool(i % 3),
                three_phase_max_current_a=8,
                battery_discharge_limit_w=4000,
                target_offset_pct=rng.choice([-10, 0, 10]),
                full_battery_soc_pct=96,
            )
            s = snap(
                100 + i * 20,
                soc=rng.choice([15, 20, 50, 70, 90, 96]),
                target=rng.choice([30, 50, 70, 85, 110]),
                raw=rng.randint(-3000, 9000),
                allowed=bool(i % 2),
            )
            s = replace(
                s,
                pv_power_w=Reading(12000, s.now),
                charger=replace(s.charger, phases=3 if i % 2 else 1, voltage_sum_v=690 if i % 2 else 230),
            )
            if i % 17 == 0:
                s = replace(s, battery_target_soc=None)
            if i % 23 == 0:
                s = replace(s, grid_export_w=None)
            before = m
            d, m = evaluate(cfg, s, m)
            cases.append(dict(config=asdict(cfg), snapshot=asdict(s), memory_before=asdict(before)))
            expected.append([asdict(d), asdict(m)])
        root = Path(__file__).resolve().parents[1]
        result = subprocess.run(
            ["node", str(root / "tools/simulator-parity.mjs")],
            input=json.dumps(cases),
            text=True,
            capture_output=True,
            check=True,
        )
        actual = json.loads(result.stdout)

        def compare(a, b):
            if isinstance(a, dict):
                self.assertEqual(a.keys(), b.keys())
                for k in a:
                    compare(a[k], b[k])
            elif isinstance(a, list):
                for x, y in zip(a, b):
                    compare(x, y)
            elif type(a) in (float, int) and type(b) in (float, int):
                self.assertAlmostEqual(a, b, places=7)
            else:
                self.assertEqual(a, b)

        compare(actual, expected)

    def test_soc_current_stages_and_caps(self):
        stages = soc_stages(70, 0, 35, 97)
        self.assertEqual(stages, (70, 75, 85, 95))

        def amp(soc, phases=1, fast=3500, cap=6000):
            return current_target(fast, soc, stages, phases, phases * 230, 6, 16, 16, 8, 6000, 800, cap, 4000, 200)[0]

        self.assertEqual(amp(70), 13)  # floor(3500/230)=15, minus 1 and another at >=14 A
        self.assertEqual(amp(95), 16)
        self.assertEqual(amp(96, 3, fast=6000), 7)  # 5.0 kW physical / 690 V wins over 8 A
        self.assertEqual(amp(96, 3, fast=6000, cap=1000), 0)
        for soc in range(101):
            self.assertLessEqual(amp(soc, 3, 6000), 8)

    def test_hold_minimum_is_immediate_even_during_current_stabilization(self):
        cfg = Config(target_enabled=True, current_change_delay_s=40)
        s = replace(snap(raw=1600, allowed=True), charger=replace(snap().charger, allowed=True, current_a=16))
        d, m = evaluate(cfg, s)
        self.assertEqual((d.action, d.current_a, d.reason), ("set_current", 6, "soc_target_hold_minimum"))
        self.assertIsNone(d.next_check_at)
        off = replace(s, charger=replace(s.charger, allowed=False))
        d, _ = evaluate(cfg, off)
        self.assertEqual(d.reason, "insufficient_surplus")

    def test_physical_ceiling_and_lost_limit_never_invent_power(self):
        cfg = Config(
            target_enabled=True,
            soc_current_enabled=True,
            full_battery_soc_pct=96,
            inverter_ac_limit_w=1000,
            battery_discharge_limit_w=4000,
        )
        s = replace(snap(soc=96, raw=100, allowed=True), pv_power_w=Reading(900, 100))
        d, m = evaluate(cfg, s)
        self.assertEqual(d.reason, "physical_power_limit")
        s = replace(
            snap(t=120, soc=96, raw=5000, allowed=True), pv_power_w=Reading(6000, 120), discharge_limit_configured=True
        )
        d, m = evaluate(cfg, s, m)
        self.assertEqual(d.action, "unchanged")
        self.assertTrue(d.reason.startswith("battery_limit_invalid_held"))

    def test_equal_valued_pv_packet_recovers_alignment(self):
        cfg = Config(target_enabled=True, soc_current_enabled=True, power_max_skew_s=10)
        o = Observer(cfg)
        s = replace(snap(raw=5000, allowed=True), pv_power_w=Reading(6000, 80))
        first = o.observe(s)
        self.assertIn("not_aligned", first.decision.reason)
        second = o.observe(replace(s, pv_power_w=Reading(6000, 100)))
        self.assertTrue(second.evaluated)
        self.assertNotIn("not_aligned", second.decision.reason)
        self.assertIsNone(o.memory.power_missing_since)

    def test_dynamic_sources_roundtrip_diagnostic_replay(self):
        from tools.replay import replay

        cfg = Config(target_enabled=True, soc_current_enabled=True, battery_discharge_limit_w=4000)
        s = replace(
            snap(raw=5000, allowed=True),
            pv_power_w=Reading(6000, 100),
            discharge_limit_w=Reading(3000, 100),
            discharge_limit_configured=True,
        )
        d, m = evaluate(cfg, s)
        row = dict(schema=2, config=asdict(cfg), snapshot=asdict(s), memory_before=asdict(Memory()), decision=asdict(d))
        self.assertTrue(replay(json.loads(json.dumps([row])))[0]["matches"])
