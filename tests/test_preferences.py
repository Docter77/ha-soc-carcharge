import unittest
from carcharge_core.preferences import load_preferences, updated_preferences, current_limit


class PreferencesTests(unittest.TestCase):
    def settings(self):
        return {"max_current_a": 32, "min_current_a": 6, "target_soc_pct": 70, "reserve_pct": 30,
                "vehicle_profiles": [{"id": "car_a"}, {"id": "car_b"}]}

    def test_roundtrip_per_car_and_all_operating_preferences(self):
        s = self.settings()
        p, targets = load_preferences(s, {})
        for key, value in [("wallbox_profile", "22 kW"), ("current", 25), ("mode", "AUTO"),
                           ("phase", "3 PH"), ("current_delay",3), ("vehicle", "car_a"), ("vehicle_target", 87),
                           ("vehicle", "car_b"), ("vehicle_target", 95), ("house_target", 75), ("reserve", 35)]:
            p, targets = updated_preferences(s, p, targets, key, value)
        restored, restored_targets = load_preferences(s, {"prefs": p, "vehicle_targets": targets})
        self.assertEqual(restored, p)
        self.assertEqual(restored_targets, {"car_a": 87, "car_b": 95})
        restored, _ = updated_preferences(s, restored, restored_targets, "vehicle", "car_a")
        self.assertEqual(restored["vehicle_target"], 87)
        self.assertNotIn("armed", restored)

    def test_profile_never_bypasses_installation_limit_and_clamps_current(self):
        s = self.settings()
        p, targets = load_preferences(s, {})
        p, targets = updated_preferences(s, p, targets, "current", 32)
        p, targets = updated_preferences(s, p, targets, "wallbox_profile", "11 kW")
        self.assertEqual(p["current"], 16)
        self.assertEqual(current_limit(s | {"max_current_a": 16}, p | {"wallbox_profile": "22 kW"}), 16)
        with self.assertRaises(ValueError):
            updated_preferences(s, p, targets, "current", 17)

    def test_corrupt_removed_profiles_and_invalid_numbers_are_not_restored(self):
        p, targets = load_preferences(self.settings(), {"prefs": {"wallbox_profile": "bad", "vehicle": "removed", "current": float("inf")}, "vehicle_targets": {"car_a": 123}})
        self.assertEqual(p["vehicle"], "auto")
        self.assertEqual(p["current"], 6)
        self.assertEqual(targets["car_a"], 80)

    def test_manual_three_phase_roundtrip_keeps_auto_selection(self):
        settings = self.settings()
        p, targets = load_preferences(settings, {})
        self.assertIs(p["manual_three_phase"], False)
        for key, value in [("phase", "1 PH"), ("manual_three_phase", True), ("mode", "AUTO")]:
            p, targets = updated_preferences(settings, p, targets, key, value)
        restored, _ = load_preferences(settings, {"prefs": p})
        self.assertIs(restored["manual_three_phase"], True)
        self.assertEqual(restored["phase"], "1 PH")
        with self.assertRaises(ValueError):
            updated_preferences(settings, p, targets, "manual_three_phase", "on")
