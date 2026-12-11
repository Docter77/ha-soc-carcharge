"""Replay normalized HA diagnostic records offline, never contact HA/devices."""

import json
import sys
from dataclasses import asdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from carcharge_core.policy import evaluate
from tools import legacy_policy_v002


def replay(records):
    results = []
    for index, record in enumerate(records):
        if record.get("schema") not in (1, 2):
            raise ValueError("Unsupported replay schema")
        # Schema 1 belongs to the unchanged live v0.0.2 observer. Preserve its
        # exact historical semantics; never deploy this offline legacy module.
        policy = legacy_policy_v002 if record["schema"] == 1 else sys.modules[evaluate.__module__]
        raw = dict(record["snapshot"])
        raw["charger"] = policy.Charger(**raw["charger"])
        raw["mode"] = policy.Mode(raw["mode"])
        for key in (
            "grid_export_w",
            "ev_power_w",
            "battery_discharge_w",
            "battery_soc",
            "battery_target_soc",
            "vehicle_soc",
            "pv_power_w",
            "discharge_limit_w",
        ):
            if raw.get(key) is not None:
                raw[key] = policy.Reading(**raw[key])
        d, _ = policy.evaluate(
            policy.Config(**record["config"]), policy.Snapshot(**raw), policy.Memory(**record["memory_before"])
        )
        results.append({"index": index, "matches": asdict(d) == record["decision"], "decision": asdict(d)})
    return results


if __name__ == "__main__":
    payload = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    if "data" in payload:  # standard HA diagnostic download envelope
        payload = payload["data"]
    results = replay(payload["records"])
    print(json.dumps(results, indent=2))
    raise SystemExit(0 if all(row["matches"] for row in results) else 1)
