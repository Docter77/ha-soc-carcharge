import unittest
from carcharge_core.normalize import InvalidData, parse_goe, power_reading


def payload(**changes):
    return {
        "fsp": True,
        "psm": 1,
        "car": 2,
        "err": 0,
        "amp": 6,
        "alw": False,
        "nrg": [230, 231, 229, 0, 0, 0, 0, 0, 0, 0, 0, 1380],
    } | changes


def parse(p, **kw):
    return parse_goe(p, **({"observed_at": 100, "now": 100, "cable_limit_a": 16, "hardware_limit_a": 16} | kw))


class NormalizeTests(unittest.TestCase):
    def test_api2_one_phase(self):
        s = parse(payload())
        self.assertEqual((s.charger.phases, s.charger.voltage_sum_v, s.power.value), (1, 230, 1380))

    def test_api2_three_phase_and_auto(self):
        for psm in (0, 2):
            s = parse(payload(fsp=False, psm=psm))
            self.assertEqual((s.charger.phases, s.charger.voltage_sum_v), (3, 690))

    def test_phase_conflict_not_guessed(self):
        with self.assertRaises(InvalidData):
            parse(payload(fsp=False, psm=1))

    def test_missing_and_malformed_feedback_rejected(self):
        for p in (
            None,
            {},
            payload(alw="false"),
            payload(fsp=1),
            payload(car=0),
            payload(err=-1),
            payload(amp=6.5),
            payload(nrg=[]),
            payload(nrg="abc"),
            payload(amp=True),
        ):
            with self.subTest(p=p), self.assertRaises(InvalidData):
                parse(p)

    def test_stale_restored_and_future_feedback_rejected(self):
        for kwargs in ({"now": 121}, {"observed_at": 101}, {"restored": True}, {"cable_limit_a": 0}):
            with self.subTest(kwargs=kwargs), self.assertRaises(InvalidData):
                parse(payload(), **kwargs)

    def test_voltage_sum_alone_does_not_hide_bad_phase(self):
        with self.assertRaises(InvalidData):
            parse(payload(fsp=False, psm=2, nrg=[100, 300, 290] + [0] * 9))

    def test_nonzero_error_is_preserved(self):
        self.assertTrue(parse(payload(err=3)).charger.error)

    def test_power_sign_and_unit_explicit(self):
        self.assertEqual(power_reading("-1.5", "kW", 100, invert=True).value, 1500)
        self.assertEqual(power_reading("0", "W", 100).value, 0)

    def test_unknown_not_coerced_to_zero(self):
        for value in ("unknown", "unavailable", "", "nan", "inf", True, None):
            with self.assertRaises(InvalidData):
                power_reading(value, "W", 100)
        with self.assertRaises(InvalidData):
            power_reading(1, "kWh", 100)


if __name__ == "__main__":
    unittest.main()
