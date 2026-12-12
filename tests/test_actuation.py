import unittest
from dataclasses import replace
from carcharge_core.actuation import Actuator
from carcharge_core.policy import Config, Charger, Snapshot, Mode, Reading
from carcharge_core.vehicles import profiles, resolve


def snap(t=100, allowed=False, current=6, phases=1, power=0):
    return Snapshot(
        t,
        Mode.MANUAL_DIRECT,
        Charger(t, True, allowed, current, phases, 230 * phases, 32, 32),
        ev_power_w=Reading(power, t),
        reconciled=True,
    )


class ActuationTests(unittest.TestCase):
    def setUp(self):
        self.cfg = Config(max_current_a=32, one_phase_max_current_a=32, three_phase_max_current_a=32)
        self.a = Actuator()

    def step(self, s, allow=True, current=10, phases=1):
        return self.a.step(s, self.cfg, allow=allow, current=current, phases=phases)

    def test_idle(self):
        self.assertIsNone(self.step(snap()))

    def test_start_requires_stopped_fresh(self):
        for s in (snap(allowed=True, power=1000), replace(snap(), now=200), snap(power=51)):
            with self.assertRaises(ValueError):
                self.a.start(s, self.cfg)

    def test_ack_before_allow(self):
        self.a.start(snap(), self.cfg)
        self.assertEqual(self.step(snap()).kind, "current")
        self.assertIsNone(self.step(snap(current=10)))
        self.assertEqual(self.step(snap(101, current=10)).value, True)
        self.assertIsNone(self.step(snap(102, allowed=True, current=10, power=2300)))

    def test_explicit_adoption_preserves_running_charge_without_output(self):
        running = snap(allowed=True, current=10, power=2300)
        self.a.adopt(running, self.cfg)
        self.assertTrue(self.a.armed)
        self.assertIsNone(self.step(running, current=10))
        recovered = Actuator(self.a.journal())
        self.assertFalse(recovered.armed)
        self.assertEqual(recovered.status, "recovery_stop")

    def test_adoption_requires_fresh_actual_charging(self):
        for value in (snap(), snap(allowed=True), replace(snap(allowed=True, power=2300), now=200)):
            with self.assertRaises(ValueError):
                Actuator().adopt(value, self.cfg)

    def test_phase_zero_settle_ack(self):
        self.a.start(snap(), self.cfg)
        self.assertIsNone(self.step(snap(), phases=3))
        self.assertIsNone(self.step(snap(104), phases=3))
        self.assertEqual(self.step(snap(105), phases=3).kind, "phases")
        self.assertIsNone(self.step(snap(105, phases=3), phases=3))
        self.assertEqual(self.step(snap(106, phases=3), phases=3).kind, "current")
        self.assertEqual(self.step(snap(107, phases=3, current=10), phases=3).kind, "allow")

    def test_stop_overrides_start(self):
        self.a.start(snap(), self.cfg)
        self.step(snap(), current=6)
        self.a.stop()
        self.assertEqual(self.step(snap(101, allowed=True, power=1380)).value, False)
        self.step(snap(102))
        self.assertFalse(self.a.owned)

    def test_restart_no_resume(self):
        self.a = Actuator({"owned": True})
        self.assertEqual(self.step(snap(allowed=True, power=1380)).value, False)
        self.assertIsNone(self.step(snap(101)))
        self.assertFalse(self.a.owned)
        self.assertIsNone(self.step(snap(102)))

    def test_missing_feedback(self):
        self.a.start(snap(), self.cfg)
        self.step(snap())
        self.assertIsNone(self.step(replace(snap(), now=200)))
        self.assertEqual(self.a.pending["attempts"], 1)

    def test_timeout(self):
        self.a.start(snap(), self.cfg)
        for t in (100, 120, 140):
            self.assertEqual(self.step(snap(t)).kind, "current")
        self.step(snap(160))
        self.assertFalse(self.a.armed)
        self.assertEqual(self.a.error, "ack_timeout")

    def test_fault(self):
        self.a.start(snap(), self.cfg)
        s = snap(101, allowed=True, power=1380)
        self.assertEqual(self.step(replace(s, charger=replace(s.charger, error=True))).value, False)

    def test_limits(self):
        self.a.start(snap(), self.cfg)
        self.assertIsNone(self.step(snap(), current=33))
        self.assertFalse(self.a.armed)


class VehicleTests(unittest.TestCase):
    def setUp(self):
        self.p = profiles(
            [
                {
                    "id": k,
                    "name": k,
                    "soc_entity": "sensor." + k + "_soc",
                    "identity_entity": "binary_sensor." + k + "_charging",
                    "identity_value": "on",
                }
                for k in ("mb", "fiat")
            ]
        )

    def test_auto(self):
        for active in ([], ["mb", "fiat"]):
            with self.assertRaises(ValueError):
                resolve(self.p, "auto", active)
        self.assertEqual(resolve(self.p, "auto", ["mb"]).profile_id, "mb")

    def test_lock(self):
        lock = resolve(self.p, "auto", ["mb"])
        with self.assertRaisesRegex(ValueError, "conflict"):
            resolve(self.p, "auto", ["fiat"], locked=lock)
        with self.assertRaisesRegex(ValueError, "missing"):
            resolve(self.p, "auto", [], locked=lock)

    def test_manual(self):
        self.assertTrue(resolve(self.p, "mb", []).manual)
        with self.assertRaises(ValueError):
            resolve(self.p, "mb", ["fiat"])

    def test_direct(self):
        self.assertIsNone(resolve(self.p, "none", []).profile_id)
        with self.assertRaises(ValueError):
            resolve(self.p, "deleted", [])

    def test_duplicate(self):
        with self.assertRaises(ValueError):
            profiles(self.p + [self.p[0]])


class AdditionalOutputTests(ActuationTests):
    def test_no_infinite_stop_retry(self):
        self.a = Actuator({"owned": True})
        for t in (100, 120, 140):
            self.assertEqual(self.step(snap(t, allowed=True, power=1380)).value, False)
        for t in (160, 180, 200):
            self.assertIsNone(self.step(snap(t, allowed=True, power=1380)))
        self.a.stop()
        self.assertEqual(self.step(snap(201, allowed=True, power=1380)).value, False)

    def test_lower_current_supersedes_pending_higher(self):
        self.a.start(snap(), self.cfg)
        self.assertEqual(self.step(snap(), current=16).value, 16)
        self.assertEqual(self.step(snap(101), current=8).value, 8)
