"""Energy accounting from one cumulative meter, never from a vehicle SOC guess."""

from dataclasses import dataclass, replace
from .policy import Reading, finite


@dataclass(frozen=True)
class EnergySession:
    session_id: str
    last_kwh: float
    last_at: float
    delivered_kwh: float = 0
    fault: str | None = None

    def __post_init__(self):
        if (
            not isinstance(self.session_id, str)
            or not self.session_id
            or any(not finite(v) or v < 0 for v in (self.last_kwh, self.last_at, self.delivered_kwh))
            or (self.fault is not None and not isinstance(self.fault, str))
        ):
            raise ValueError("Corrupt persisted session")

    @classmethod
    def start(cls, session_id: str, reading: Reading, now: float, max_age_s: float = 20):
        if (
            not session_id
            or not finite(now)
            or not finite(max_age_s)
            or max_age_s <= 0
            or not reading.valid(now, max_age_s, 0, 1e12)
        ):
            raise ValueError("Fresh cumulative meter and unique session ID required")
        return cls(session_id, reading.value, reading.observed_at)

    def observe(
        self,
        reading: Reading,
        now: float,
        max_power_w: float,
        meter_resolution_kwh: float = 0.001,
        max_age_s: float = 20,
    ):
        if self.fault:
            return self
        if not finite(max_power_w) or max_power_w <= 0 or not finite(meter_resolution_kwh) or meter_resolution_kwh < 0:
            raise ValueError("Invalid physical bounds")
        if not finite(now) or not finite(max_age_s) or max_age_s <= 0 or not reading.valid(now, max_age_s, 0, 1e12):
            return replace(self, fault="meter_invalid")
        if reading.observed_at < self.last_at:
            return self  # delayed packet, no rollback and no credit
        if reading.observed_at == self.last_at:
            return self if reading.value == self.last_kwh else replace(self, fault="meter_timestamp_conflict")
        delta = reading.value - self.last_kwh
        if delta < 0:
            return replace(self, fault="meter_reset_reconcile_required")
        bound = max_power_w * (reading.observed_at - self.last_at) / 3600000 + meter_resolution_kwh
        if delta > bound + 1e-9:
            return replace(self, fault="meter_jump")
        return replace(
            self, last_kwh=reading.value, last_at=reading.observed_at, delivered_kwh=self.delivered_kwh + delta
        )
