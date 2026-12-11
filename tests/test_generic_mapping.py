"""Vendor-neutral input boundary tested without HA or device/network access."""

import importlib
from datetime import datetime, timezone
from pathlib import Path
import sys
from types import ModuleType, SimpleNamespace
import unittest

NAME = "_isolated_observer_mapping"
package = ModuleType(NAME)
package.__path__ = [str(Path(__file__).resolve().parents[1] / "custom_components/carcharge_observer")]
sys.modules.setdefault(NAME, package)
settings = importlib.import_module(NAME + ".settings")
mapping = importlib.import_module(NAME + ".mapping")


def row(value, unit=None, at=1000, **attrs):
    return SimpleNamespace(
        state=str(value),
        attributes={"unit_of_measurement": unit, **attrs},
        last_reported=datetime.fromtimestamp(at, timezone.utc),
    )


def fixture():
    options = dict(
        feedback_mode="entities",
        target_mode="surplus",
        feedback_entity="sensor.ev_power",
        grid_entity="sensor.grid",
        cable_entity="sensor.cable",
        hardware_entity="sensor.hardware",
        connected_entity="binary_sensor.connected",
        allowed_entity="switch.allowed",
        fault_entity="binary_sensor.fault",
        current_entity="sensor.current",
        phases_entity="sensor.phases",
        voltage_entity="sensor.voltage",
    )
    states = {
        "sensor.ev_power": row(1.38, "kW"),
        "sensor.grid": row(-1000, "W"),
        "sensor.cable": row(32, "A"),
        "sensor.hardware": row(16, "A"),
        "binary_sensor.connected": row("on"),
        "switch.allowed": row("on"),
        "binary_sensor.fault": row("off"),
        "sensor.current": row(6, "A"),
        "sensor.phases": row(1),
        "sensor.voltage": row(230, "V"),
    }
    return settings.validate(options), states


class GenericMappingTests(unittest.TestCase):
    def build(self, d, states):
        return mapping.build_snapshot(states, d, settings.config(d), 1000)

    def test_one_three_phase_and_kw(self):
        d, states = fixture()
        for phases, voltage in [(1, 230), (3, 690)]:
            states["sensor.phases"] = row(phases)
            states["sensor.voltage"] = row(voltage, "V")
            s, issues, _ = self.build(d, states)
            self.assertEqual(issues, ())
            self.assertEqual(s.charger.phases, phases)
            self.assertEqual(s.ev_power_w.value, 1380)

    def test_every_required_feedback_missing_stale_restored(self):
        d, original = fixture()
        for key in ("feedback_entity",) + settings.GENERIC:
            for kind in ("missing", "unavailable", "stale", "restored", "future"):
                with self.subTest(key=key, kind=kind):
                    states = dict(original)
                    eid = d[key]
                    old = states[eid]
                    if kind == "missing":
                        del states[eid]
                    else:
                        states[eid] = row(
                            "unavailable" if kind == "unavailable" else old.state,
                            old.attributes["unit_of_measurement"],
                            979 if kind == "stale" else 1001 if kind == "future" else 1000,
                            restored=kind == "restored",
                        )
                    s, issues, _ = self.build(d, states)
                    self.assertTrue(issues[0].startswith("charger:"))
                    self.assertFalse(s.charger.valid(1000, settings.config(d)))

    def test_boolean_unknown_and_fault(self):
        d, states = fixture()
        for val in ("true", "yes", "1", "unknown"):
            states["binary_sensor.fault"] = row(val)
            self.assertTrue(self.build(d, states)[1])
        states["binary_sensor.fault"] = row("on")
        s, issues, _ = self.build(d, states)
        self.assertEqual(issues, ())
        self.assertTrue(s.charger.error)

    def test_unplugged_is_known_not_unknown(self):
        d, states = fixture()
        states["binary_sensor.connected"] = row("off")
        s, issues, _ = self.build(d, states)
        self.assertEqual(issues, ())
        self.assertFalse(s.charger.connected)

    def test_units_voltages_and_integer_limits(self):
        for entity, bad in [
            ("sensor.ev_power", row(-1, "W")),
            ("sensor.ev_power", row("nan", "W")),
            ("sensor.current", row(6.5, "A")),
            ("sensor.phases", row(2)),
            ("sensor.phases", row(1, "W")),
            ("sensor.voltage", row(400, "V")),
            ("sensor.voltage", row(230, "W")),
        ]:
            d, states = fixture()
            states[entity] = bad
            self.assertTrue(self.build(d, states)[1], entity)

    def test_snapshot_uses_oldest_and_alignment(self):
        d, states = fixture()
        states["switch.allowed"] = row("on", at=990)
        self.assertEqual(self.build(d, states)[0].charger.observed_at, 990)
        states["switch.allowed"] = row("on", at=989)
        self.assertIn("feedback_samples_not_aligned", self.build(d, states)[1][0])

    def test_incomplete_duplicate_and_wrong_domain_rejected(self):
        d, _ = fixture()
        for key in settings.GENERIC:
            with self.assertRaises(ValueError):
                settings.validate(d | {key: ""})
        for change in ({"current_entity": "sensor.cable"}, {"fault_entity": "sensor.bad"}, {"feedback_mode": "guess"}):
            with self.assertRaises(ValueError):
                settings.validate(d | change)

    def test_legacy_defaults_and_dormant_sources(self):
        d, _ = fixture()
        d.pop("feedback_mode")
        legacy = settings.validate(d)
        self.assertEqual(legacy["feedback_mode"], "goe")
        self.assertFalse(set(legacy[k] for k in settings.GENERIC) & set(settings.source_ids(legacy)))

    def test_repeated_equal_reports_are_fresh(self):
        d, states = fixture()
        for key in settings.GENERIC:
            r = states[d[key]]
            r.last_changed = datetime.fromtimestamp(100, timezone.utc)
        self.assertEqual(self.build(d, states)[1], ())
