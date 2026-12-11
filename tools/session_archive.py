"""Bounded local observer journal. No HA/device access and no actuator capability."""

import hashlib
import json
from collections import Counter
from pathlib import Path

from tools.replay import replay


class ArchiveFull(ValueError):
    pass


def encoded(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode("utf-8")


def digest(record):
    return hashlib.sha256(encoded(record)).hexdigest()


class SessionArchive:
    """Append-only batches, bounded disk usage; explicit missing decisions and restarts."""

    def __init__(self, path, max_bytes=20 * 1024 * 1024):
        self.path = Path(path)
        if type(max_bytes) is not int or max_bytes < 1024:
            raise ValueError("Invalid archive capacity")
        self.max_bytes = max_bytes
        self.counter = None
        self.recent = set()
        self.segment = 0
        self.size = 0
        if self.path.exists():
            self.size = self.path.stat().st_size
            if self.size > max_bytes:
                raise ArchiveFull("Existing archive exceeds capacity")
            for line in self.path.read_bytes().splitlines():
                row = json.loads(line)
                if row.get("schema") != 1:
                    raise ValueError("Unknown archive schema")
                self._accept(row)

    def _accept(self, row):
        if row["type"] == "batch":
            self.counter = row["counter"]
            self.segment = row["segment"]
            self.recent = set(row["window_hashes"])

    def _append(self, row):
        data = encoded(row) + b"\n"
        if self.size + len(data) > self.max_bytes:
            raise ArchiveFull("Archive full; capture stopped without deleting earlier evidence")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("ab") as stream:
            stream.write(data)
            stream.flush()
        self.size += len(data)
        self._accept(row)
        return row

    def ingest(self, payload):
        data = payload.get("data", payload)
        if data.get("observation_only") is not True or data.get("recording_enabled") is not True:
            raise ValueError("Active read-only replay recording required")
        count = data.get("counters", {}).get("core_evaluations")
        records = data.get("records")
        if type(count) is not int or count < 0 or not isinstance(records, list) or len(records) > 256:
            raise ValueError("Invalid diagnostic window")
        # Exclude the HA envelope, source IDs, network configuration and arbitrary additions.
        records = [{k: r[k] for k in ("schema", "config", "memory_before", "snapshot", "decision")} for r in records]
        encoded(records)  # Reject NaN/Infinity before serialization or evaluation.
        checks = replay(records)
        if not all(r["matches"] for r in checks):
            raise ValueError("Replay mismatch; do not silently accept incompatible decisions")
        hashes = [digest(r) for r in records]
        reset = self.counter is not None and count < self.counter
        old = set() if reset else self.recent
        fresh = [r for r, key in zip(records, hashes) if key not in old]
        first = self.counter is None
        expected = count if first or reset else count - self.counter
        missing = max(0, expected - len(fresh))
        if not first and not reset and expected == 0 and not fresh:
            return {"type": "unchanged", "new_records": 0}
        return self._append({
            "schema": 1, "type": "batch", "segment": self.segment + int(reset),
            "counter": count, "restart_detected": reset, "missing_decisions": missing,
            "initial_prefix_missing": missing if first else 0,
            "continuity_uncertain": len(fresh) > expected,
            "window_hashes": hashes, "records": fresh,
        })

    def error(self, code):
        # Callers pass a fixed category, never an exception containing a URL/token.
        if code not in {"fetch_failed", "invalid_payload"}:
            raise ValueError("Unknown capture error")
        return self._append({"schema": 1, "type": "error", "code": code})


def summarize(path):
    rows = [json.loads(x) for x in Path(path).read_bytes().splitlines()]
    batches = [x for x in rows if x["type"] == "batch"]
    records = [r for b in batches for r in b["records"]]
    reasons = Counter(r["decision"]["reason"] for r in records)
    connected = Counter(str(r["snapshot"]["charger"]["connected"]).lower() for r in records)
    charging = sum(
        r["snapshot"]["charger"]["allowed"] is True
        and r["snapshot"]["ev_power_w"] is not None
        and r["snapshot"]["ev_power_w"]["value"] > 100
        for r in records
    )
    return {
        "records": len(records), "bytes": Path(path).stat().st_size,
        "segments": 1 + sum(b["restart_detected"] for b in batches) if batches else 0,
        "missing_decisions": sum(b["missing_decisions"] for b in batches),
        "uncertain_batches": sum(b["continuity_uncertain"] for b in batches),
        "fetch_errors": sum(r["type"] == "error" for r in rows),
        "replay_mismatches": sum(not x["matches"] for x in replay(records)),
        "reasons": dict(reasons), "connected": dict(connected),
        "charging_observations": charging,
        "first_observed": records[0]["snapshot"]["now"] if records else None,
        "last_observed": records[-1]["snapshot"]["now"] if records else None,
        "complete_charge_cycle_proven": False,
        "note": "Decision samples, not continuous telemetry or a full-cycle acceptance certificate.",
    }
