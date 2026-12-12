"""Strict data boundary for offline go-e API-v2 snapshots and HA power states.

No discovery or transport. Caller supplies a documented source timestamp, not
an arbitrary helper refresh time. Device capability discovery remains pending.
"""

from dataclasses import dataclass
from collections.abc import Mapping
from .policy import Charger, Config, Reading, finite


class InvalidData(ValueError):
    pass


def number(raw: object) -> float:
    if type(raw) is str:
        try:
            raw = float(raw)
        except ValueError as exc:
            raise InvalidData("not_numeric") from exc
    if not finite(raw):
        raise InvalidData("not_finite_number")
    return float(raw)


def integer(raw: object) -> int:
    n = number(raw)
    if n != int(n):
        raise InvalidData("not_integer")
    return int(n)


def power_reading(
    raw: object, unit: str, observed_at: float, *, invert: bool = False, restored: bool = False
) -> Reading:
    if unit not in ("W", "kW") or type(invert) is not bool or type(restored) is not bool:
        raise InvalidData("power_unit_or_flags_invalid")
    if not finite(observed_at) or observed_at < 0:
        raise InvalidData("source_timestamp_invalid")
    value = number(raw) * (1000 if unit == "kW" else 1) * (-1 if invert else 1)
    if not finite(value):
        raise InvalidData("power_overflow")
    return Reading(value, observed_at, restored)


@dataclass(frozen=True)
class GoeSample:
    charger: Charger
    power: Reading


def parse_goe(
    payload: Mapping,
    *,
    observed_at: float,
    now: float,
    cable_limit_a: int,
    hardware_limit_a: int,
    restored: bool = False,
    config: Config = Config(),
) -> GoeSample:
    if not isinstance(payload, Mapping):
        raise InvalidData("payload_not_object")
    try:
        fsp, allowed = payload["fsp"], payload["alw"]
        psm, car, error = (integer(payload[k]) for k in ("psm", "car", "err"))
        current = integer(payload["amp"])
        nrg = payload["nrg"]
    except (KeyError, TypeError) as exc:
        raise InvalidData("missing_feedback") from exc
    if type(fsp) is not bool or type(allowed) is not bool or car not in (1, 2, 3, 4) or error < 0:
        raise InvalidData("invalid_feedback_state")
    if not (psm == 0 or (psm == 1 and fsp) or (psm == 2 and not fsp)):
        raise InvalidData("phase_feedback_conflict")
    if not isinstance(nrg, (list, tuple)) or len(nrg) < 12:
        raise InvalidData("nrg_missing")
    count = 1 if fsp else 3
    volts = [number(v) for v in nrg[:count]]
    if any(not 180 <= v <= 260 for v in volts):
        raise InvalidData("phase_voltage_invalid")
    # API-v2 nrg index 11 is the total active charging power in W.
    power = number(nrg[11])
    if not 0 <= power <= 50000:
        raise InvalidData("ev_power_invalid")
    c = Charger(
        observed_at,
        car != 1,
        allowed,
        current,
        count,
        sum(volts),
        cable_limit_a,
        hardware_limit_a,
        error != 0,
        restored,
    )
    if not finite(now) or not c.valid(now, config):
        raise InvalidData("feedback_stale_or_invalid")
    return GoeSample(c, Reading(power, observed_at))
