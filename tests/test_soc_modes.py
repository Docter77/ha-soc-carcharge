from dataclasses import asdict
import json
from pathlib import Path
import subprocess
import unittest
from carcharge_core.policy import Config, Snapshot, Charger, Reading, Memory, evaluate
from carcharge_core.phase import PhaseConfig, PhaseMemory, phase_plan


class SocModesTests(unittest.TestCase):
    def test_manual_soc_and_direct_python_js_parity(self):
        rows, expected = [], []
        cfg = Config(start_delay_s=0)
        for mode in ("manual_soc", "manual_direct"):
            for soc in (None, 0, 79.9, 80, 100):
                for t in (100, 1100):
                    for allowed in (False, True):
                        s = Snapshot(
                            t,
                            mode,
                            Charger(t, True, allowed, 6, 1, 230, 16, 16),
                            owner="carcharge",
                            reconciled=True,
                            manual_current_a=10,
                            vehicle_soc_configured=mode == "manual_soc",
                            vehicle_target_soc=80,
                            vehicle_soc=Reading(soc, 100) if soc is not None else None,
                        )
                        d, m = evaluate(cfg, s, Memory())
                        rows.append(dict(config=asdict(cfg), snapshot=asdict(s), memory_before=asdict(Memory())))
                        expected.append([asdict(d), asdict(m)])
                        if mode == "manual_soc" and soc is not None and soc >= 80 and t == 100:
                            self.assertEqual(d.reason, "vehicle_soc_target_reached")
                        if mode == "manual_soc" and (soc is None or t == 1100):
                            self.assertNotEqual(d.action, "stop")
        root = Path(__file__).resolve().parents[1]
        got = json.loads(
            subprocess.run(
                ["node", str(root / "tools/simulator-parity.mjs")],
                input=json.dumps(rows),
                text=True,
                capture_output=True,
                check=True,
            ).stdout
        )
        self.assertEqual(got, expected)

    def test_phase_plan_parity_boundary_and_safety(self):
        rows, expected = [], []
        c = PhaseConfig()
        for phase in (1, 3):
            for slow in (0, 4339, 4340, 4839, 4840, 8000):
                for soc in (72.9, 73, 74.9, 75, 96):
                    for mode in ("pv", "manual"):
                        m = PhaseMemory()
                        for t in (0, 119, 120, 179, 180, 185, 360, 600):
                            x = dict(
                                now=t,
                                phases=phase,
                                allowed=True,
                                power_w=1380,
                                feedback_fresh=True,
                                slow_w=slow,
                                soc=soc,
                                soc_threshold=75,
                                inputs_fresh=True,
                                mode=mode,
                                requested=3 if phase == 1 else 1,
                            )
                            before = m
                            d, m = phase_plan(c, m, **x)
                            rows.append(dict(config=asdict(c), memory=asdict(before), input=x))
                            expected.append([d, asdict(m)])
        root = Path(__file__).resolve().parents[1]
        got = json.loads(
            subprocess.run(
                ["node", str(root / "tools/phase-parity.mjs")],
                input=json.dumps(rows),
                text=True,
                capture_output=True,
                check=True,
            ).stdout
        )
        self.assertEqual(got, expected)
        with self.assertRaises(ValueError):
            PhaseConfig(min_interval_s=359)
        for power in (float("nan"), -1, 51, None):
            d, _ = phase_plan(
                c,
                PhaseMemory(stage="stopping", started=0, target=3),
                now=10,
                phases=1,
                allowed=False,
                power_w=power,
                feedback_fresh=True,
                slow_w=8000,
                soc=90,
                soc_threshold=75,
                inputs_fresh=True,
            )
            self.assertEqual(d.action if hasattr(d, "action") else d["action"], "stop")

    def test_fractional_soc_rounding_matches_python(self):
        values = [i / 20 for i in range(2001)] + [67.25, 67.35, 72.25, 85.15]
        root = Path(__file__).resolve().parents[1]
        result = subprocess.run(
            ["node", str(root / "tools/rounding-parity.mjs")],
            input=json.dumps(values),
            text=True,
            capture_output=True,
            check=True,
        )
        self.assertEqual(json.loads(result.stdout), [round(x, 1) for x in values])

    def test_auto_lock_manual_exception_and_loss(self):
        c = PhaseConfig()
        m = PhaseMemory(last_switch=100)
        x = dict(
            now=459,
            phases=1,
            allowed=True,
            power_w=1000,
            feedback_fresh=True,
            slow_w=8000,
            soc=90,
            soc_threshold=75,
            inputs_fresh=True,
        )
        self.assertEqual(phase_plan(c, m, **x)[0]["reason"], "phase_cooldown")
        self.assertEqual(phase_plan(c, m, **(x | dict(mode="manual", requested=3)))[0]["action"], "stop")
        self.assertEqual(phase_plan(c, m, **(x | dict(now=460)))[0]["reason"], "phase_qualifying")
        self.assertEqual(
            phase_plan(c, PhaseMemory(candidate=3, since=0), **(x | dict(inputs_fresh=False, now=1000)))[0]["action"],
            "none",
        )
