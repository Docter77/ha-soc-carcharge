import unittest
from test_generic_mapping import fixture, row, settings, mapping


class PowerSourcesTests(unittest.TestCase):
    def test_multiple_pv_converts_units_sums_distinct_sources_and_keeps_oldest_time(self):
        _, states = fixture()
        states.update({"sensor.pv_a": row(1.5, "kW", 1000), "sensor.pv_b": row(700, "W", 1003)})
        result = mapping.aggregate_power(states, ["sensor.pv_a", "sensor.pv_b"])
        self.assertEqual(result.value, 2200)
        self.assertEqual(result.observed_at, 1000)
        states.pop("sensor.pv_b")
        with self.assertRaises(ValueError):
            mapping.aggregate_power(states, ["sensor.pv_a", "sensor.pv_b"])

    def test_split_grid_and_sign_reversal_produce_same_whole_home_export(self):
        options, states = fixture()
        cfg = settings.config(settings.validate(options))
        states.update({"sensor.import": row(300, "W"), "sensor.export": row(-1.2, "kW")})
        data = settings.validate(options | {"grid_mode": "separate", "grid_import_entity": "sensor.import", "grid_export_entity": "sensor.export", "export_source_positive": False})
        self.assertEqual(mapping.grid_power(states, data, cfg).value, 900)
        data["export_source_positive"] = True
        with self.assertRaises(ValueError):
            mapping.grid_power(states, data, cfg)

    def test_signed_import_and_export_conventions_are_explicit(self):
        options, states = fixture()
        data = settings.validate(options)
        cfg = settings.config(data)
        self.assertEqual(mapping.grid_power(states, data, cfg).value, 1000)
        data["grid_import_positive"] = False
        self.assertEqual(mapping.grid_power(states, data, cfg).value, -1000)

    def test_duplicate_pv_sources_and_incomplete_grid_pair_are_rejected(self):
        options, _ = fixture()
        for extra in ({"pv_entities": ["sensor.pv", "sensor.pv"]}, {"grid_mode": "separate", "grid_import_entity": "sensor.import"}):
            with self.assertRaises(ValueError):
                settings.validate(options | extra)
