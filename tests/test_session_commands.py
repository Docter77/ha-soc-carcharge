import unittest
from dataclasses import asdict
from carcharge_core.policy import Reading
from carcharge_core.session import EnergySession
from carcharge_core.commands import Command, Pending, prepare, acknowledge


class EnergyTests(unittest.TestCase):
    def test_new_target_uses_current_meter_as_baseline(self):
        s = EnergySession.start("session-1", Reading(1234, 100), 100)
        self.assertEqual(s.delivered_kwh, 0)

    def test_duplicate_does_not_double_count(self):
        s = EnergySession.start("s", Reading(100, 0), 0)
        s = s.observe(Reading(101, 600), 600, 11000)
        self.assertAlmostEqual(s.delivered_kwh, 1)
        self.assertEqual(s.observe(Reading(101, 600), 600, 11000), s)

    def test_meter_reset_latches_fault(self):
        s = EnergySession.start("s", Reading(100, 0), 0)
        s = s.observe(Reading(0, 10), 10, 11000)
        self.assertEqual(s.fault, "meter_reset_reconcile_required")
        self.assertEqual(s.observe(Reading(100, 20), 20, 11000), s)

    def test_unphysical_jump_rejected(self):
        s = EnergySession.start("s", Reading(100, 0), 0)
        self.assertEqual(s.observe(Reading(101, 5), 5, 11000).fault, "meter_jump")

    def test_out_of_order_packet_ignored(self):
        s = EnergySession.start("s", Reading(100, 100), 100)
        self.assertEqual(s.observe(Reading(99.99, 99), 101, 11000), s)

    def test_same_timestamp_different_value_fault(self):
        s = EnergySession.start("s", Reading(100, 100), 100)
        self.assertEqual(s.observe(Reading(101, 100), 100, 11000).fault, "meter_timestamp_conflict")

    def test_restored_or_stale_meter_cannot_start(self):
        for reading in (Reading(100, 100, True), Reading(100, 50), Reading(float("nan"), 100)):
            with self.assertRaises(ValueError):
                EnergySession.start("s", reading, 100)

    def test_persistence_roundtrip_does_not_credit_again(self):
        s = EnergySession.start("s", Reading(100, 100), 100).observe(Reading(101, 700), 700, 11000)
        restored = EnergySession(**asdict(s))
        self.assertEqual(restored.observe(Reading(101, 700), 700, 11000).delivered_kwh, 1)


class JournalTests(unittest.TestCase):
    def test_first_intent_is_not_confirmation(self):
        p, status = prepare(None, Command("session", "allow", True), 100)
        self.assertEqual(status, "would_send")
        self.assertFalse(p.acknowledged)

    def test_retries_bounded_and_rate_limited(self):
        cmd = Command("s", "current", 10)
        p, _ = prepare(None, cmd, 100)
        self.assertEqual(prepare(p, cmd, 159)[1], "retry_wait")
        p, _ = prepare(p, cmd, 160)
        p, _ = prepare(p, cmd, 220)
        self.assertEqual((p.attempts, prepare(p, cmd, 280)[1]), (3, "attempts_exhausted"))

    def test_pending_target_not_replaced_by_another_start(self):
        p, _ = prepare(None, Command("s", "current", 10), 100)
        self.assertEqual(prepare(p, Command("s", "allow", True), 101)[1], "pending_confirmation")

    def test_stop_preempts_own_pending_start(self):
        p, _ = prepare(None, Command("s", "allow", True), 100)
        p, status = prepare(p, Command("s", "allow", False), 101)
        self.assertEqual((status, p.command.value), ("would_send", False))

    def test_stop_does_not_preempt_other_owner(self):
        p, _ = prepare(None, Command("other", "allow", True), 100)
        self.assertEqual(prepare(p, Command("s", "allow", False), 101)[1], "owner_conflict")

    def test_ack_requires_newer_fresh_nonrestored_matching_type(self):
        p = Pending(Command("s", "allow", True), 100)
        for value, stamp, now, restored in (
            (True, 99, 100, False),
            (True, 100, 100, False),
            (True, 101, 150, False),
            (True, 110, 105, False),
            (True, 101, 101, True),
            (1, 101, 101, False),
            (False, 101, 101, False),
        ):
            with self.subTest(value=value, stamp=stamp, now=now):
                self.assertFalse(acknowledge(p, value, stamp, now, restored).acknowledged)
        self.assertTrue(acknowledge(p, True, 101, 101).acknowledged)

    def test_ack_suppresses_duplicate(self):
        cmd = Command("s", "current", 10)
        p = acknowledge(Pending(cmd, 100), 10, 101, 101)
        self.assertEqual(prepare(p, cmd, 200)[1], "already_confirmed")

    def test_phase_not_available_in_prototype(self):
        with self.assertRaises(ValueError):
            Command("s", "phase", 3)

    def test_corrupt_pending_journal_rejected(self):
        for kwargs in ({"issued_at": float("nan")}, {"attempts": 0}, {"acknowledged": "true"}):
            with self.assertRaises(ValueError):
                Pending(**({"command": Command("s", "current", 6), "issued_at": 100} | kwargs))


if __name__ == "__main__":
    unittest.main()
