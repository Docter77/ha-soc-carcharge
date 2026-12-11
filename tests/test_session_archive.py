import json
import tempfile
import unittest
from dataclasses import asdict
from pathlib import Path

from carcharge_core.policy import Config, Memory, evaluate
from test_policy import sample
from tools.session_archive import ArchiveFull, SessionArchive, summarize


def record(t):
    snapshot = sample(now=t)
    config, memory = Config(), Memory()
    decision, _ = evaluate(config, snapshot, memory)
    return {"schema": 2, "config": asdict(config), "memory_before": asdict(memory),
            "snapshot": asdict(snapshot), "decision": asdict(decision)}


def export(times, count):
    return {"data": {"observation_only": True, "recording_enabled": True,
                     "counters": {"core_evaluations": count}, "records": [record(t) for t in times]}}


class ArchiveTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "session.jsonl"
        self.archive = SessionArchive(self.path)

    def test_overlap_resume_and_replay(self):
        self.archive.ingest(export([1000, 1001], 2))
        self.archive = SessionArchive(self.path)
        self.archive.ingest(export([1001, 1002], 3))
        self.assertEqual(summarize(self.path)["records"], 3)
        self.assertEqual(summarize(self.path)["replay_mismatches"], 0)
        self.assertEqual(summarize(self.path)["missing_decisions"], 0)

    def test_identical_export_does_not_write(self):
        d = export([1000], 1)
        self.archive.ingest(d)
        size = self.path.stat().st_size
        self.archive.ingest(d)
        self.assertEqual(self.path.stat().st_size, size)

    def test_full_ring_reports_lost_prefix(self):
        self.archive.ingest(export(range(1000, 1256), 400))
        self.assertEqual(summarize(self.path)["missing_decisions"], 144)

    def test_overflow_between_exports(self):
        self.archive.ingest(export([1000], 1))
        self.archive.ingest(export([1300, 1301], 301))
        self.assertEqual(summarize(self.path)["missing_decisions"], 298)

    def test_restart_creates_new_segment(self):
        self.archive.ingest(export([1000, 1001], 2))
        self.archive.ingest(export([2000], 1))
        self.assertEqual(summarize(self.path)["segments"], 2)

    def test_equal_counter_different_window_marks_uncertainty(self):
        self.archive.ingest(export([1000], 1))
        self.archive.ingest(export([2000], 1))
        self.assertEqual(summarize(self.path)["uncertain_batches"], 1)

    def test_disk_cap_keeps_prior_bytes(self):
        self.archive = SessionArchive(self.path, max_bytes=5000)
        self.archive.ingest(export([1000], 1))
        before = self.path.read_bytes()
        with self.assertRaises(ArchiveFull):
            self.archive.ingest(export(range(1001, 1100), 100))
        self.assertEqual(self.path.read_bytes(), before)

    def test_bad_replay_does_not_write(self):
        d = export([1000], 1)
        d["data"]["records"][0]["decision"]["reason"] = "wrong"
        with self.assertRaises(ValueError):
            self.archive.ingest(d)
        self.assertFalse(self.path.exists())

    def test_recording_disabled_rejected(self):
        d = export([], 0)
        d["data"]["recording_enabled"] = False
        with self.assertRaises(ValueError):
            self.archive.ingest(d)

    def test_private_envelope_not_stored(self):
        d = export([1000], 1)
        d["token"] = "secret-example"
        d["data"]["source_entity"] = "private_example"
        self.archive.ingest(d)
        self.assertNotIn("secret-example", self.path.read_text())
        self.assertNotIn("private_example", self.path.read_text())

    def test_error_category_only(self):
        self.archive.error("fetch_failed")
        self.assertEqual(summarize(self.path)["fetch_errors"], 1)
        with self.assertRaises(ValueError):
            self.archive.error("http://secret")

    def test_corrupt_archive_rejected(self):
        self.path.write_text('{"schema":1')
        with self.assertRaises(json.JSONDecodeError):
            SessionArchive(self.path)

    def test_long_trace_is_bounded_and_exact(self):
        for i in range(0, 2000, 100):
            self.archive.ingest(export(range(1000 + max(0, i - 100), 1100 + i), i + 100))
        summary = summarize(self.path)
        self.assertEqual(summary["records"], 2000)
        self.assertEqual(summary["missing_decisions"], 0)
        self.assertFalse(summary["complete_charge_cycle_proven"])


if __name__ == "__main__":
    unittest.main()
