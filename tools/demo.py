"""Synthetic offline trace; printing an intent never calls a charger."""

import json
import sys
from dataclasses import asdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from carcharge_core.policy import Charger, Config, Mode, Reading, Snapshot
from carcharge_core.observer import Observer


def run():
    o = Observer(Config())
    scenarios = [
        (0, 3000, 0, False, 6, "none", "Sonne: Anlauf pruefen"),
        (30, 3000, 0, False, 6, "none", "Gleiche Daten: keine neue Auswertung"),
        (60, 3000, 0, False, 6, "none", "Sollstrom vor Start"),
        (65, 3000, 0, False, 12, "carcharge", "Simulierte Strombestaetigung"),
        (70, 300, 2760, True, 12, "carcharge", "Simulierte Ladefreigabe"),
        (80, -2760, 2760, True, 12, "carcharge", "Wolke beginnt"),
        (140, -2760, 2760, True, 12, "carcharge", "Wolkenfrist erreicht"),
        (145, 0, 0, False, 12, "carcharge", "Simulierter Stopp bestaetigt"),
        (150, 3000, 0, False, 12, "external", "Fremder Regler besitzt Ladepunkt"),
    ]
    output = []
    previous = None
    for now, grid, ev, allowed, current, owner, label in scenarios:
        # Simulate the charger's regular fresh telemetry between the landmarks.
        if previous is not None:
            old_now, old_grid, old_ev, old_allowed, old_current, old_owner, _ = previous
            for tick in range(old_now + 5, now, 5):
                o.observe(
                    Snapshot(
                        tick,
                        Mode.PV,
                        Charger(tick, True, old_allowed, old_current, 1, 230, 16, 16),
                        Reading(old_grid, tick),
                        Reading(old_ev, tick),
                        owner=old_owner,
                        reconciled=True,
                    )
                )
        s = Snapshot(
            now,
            Mode.PV,
            Charger(now, True, allowed, current, 1, 230, 16, 16),
            Reading(grid, now),
            Reading(ev, now),
            owner=owner,
            reconciled=True,
        )
        r = o.observe(s)
        output.append({"at_s": now, "case": label, **asdict(r)})
        previous = (now, grid, ev, allowed, current, owner, label)
    return output


if __name__ == "__main__":
    print(json.dumps(run(), indent=2, ensure_ascii=False))
