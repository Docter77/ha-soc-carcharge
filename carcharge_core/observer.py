"""Read-only event coalescing for offline replay and a future HA adapter.

Caller delivers relevant events and the returned deadline. No background loop,
thread, network, HA imports or actuator capability exists here.
"""

from dataclasses import dataclass, replace
from .policy import Config, Decision, Memory, Mode, Snapshot, evaluate, finite


def signature(s: Snapshot, cfg: Config) -> tuple:
    c = s.charger
    values = (
        s.mode,
        s.owner,
        s.restore_pending,
        s.reconciled,
        s.has_battery,
        s.target_source_configured,
        s.discharge_limit_configured,
        s.manual_current_a,
        s.user_current_limit_a,
        s.manual_session_valid,
        s.target_kwh,
        s.vehicle_target_soc,
        s.vehicle_soc_configured,
        s.delivered_kwh,
        c.connected,
        c.allowed,
        c.current_a,
        c.phases,
        c.voltage_sum_v,
        c.cable_limit_a,
        c.hardware_limit_a,
        c.error,
        c.valid(s.now, cfg),
    )
    # Python equates True with 1 and 6 with 6.0. Safety validation does not.
    values = tuple((type(value).__name__, value) for value in values)
    for r in (
        s.grid_export_w,
        s.ev_power_w,
        s.battery_discharge_w,
        s.battery_soc,
        s.battery_target_soc,
        s.vehicle_soc,
        s.pv_power_w,
        s.discharge_limit_w,
    ):
        values += (
            None
            if r is None
            else (
                type(r.value).__name__,
                r.value,
                type(r.restored).__name__,
                r.restored,
                r.valid(
                    s.now,
                    900
                    if r is s.vehicle_soc
                    else cfg.target_max_age_s
                    if r is s.battery_target_soc
                    else cfg.power_max_age_s,
                    -1e12,
                    1e12,
                ),
            ),
        )
    stamps = [r.observed_at for r in (s.grid_export_w, s.ev_power_w) if r is not None]
    stamps.append(c.observed_at)
    if s.has_battery and s.battery_discharge_w is not None:
        stamps.append(s.battery_discharge_w.observed_at)
    if cfg.soc_current_enabled:
        stamps.extend(
            r.observed_at
            for r in (s.pv_power_w, s.discharge_limit_w if s.discharge_limit_configured else None)
            if r is not None
        )
    aligned = all(finite(t) for t in stamps) and max(stamps) - min(stamps) <= cfg.power_max_skew_s
    return values + (aligned,)


def next_deadline(s: Snapshot, cfg: Config, d: Decision) -> float | None:
    # Staleness must be evaluated even if no state_changed event ever arrives.
    candidates = [s.charger.observed_at + cfg.charger_max_age_s + 0.001] if finite(s.charger.observed_at) else []
    readings = []
    if s.mode == Mode.PV:
        readings += [s.grid_export_w, s.ev_power_w]
        if s.has_battery:
            readings.append(s.battery_discharge_w)
    if cfg.reserve_pct is not None or cfg.full_battery_soc_pct is not None or cfg.target_enabled:
        readings.append(s.battery_soc)
    candidates += [
        r.observed_at + cfg.power_max_age_s + 0.001 for r in readings if r is not None and finite(r.observed_at)
    ]
    if cfg.soc_current_enabled:
        candidates += [
            r.observed_at + cfg.power_max_age_s + 0.001 for r in (s.pv_power_w, s.discharge_limit_w) if r is not None
        ]
    if s.mode == Mode.MANUAL_SOC and s.vehicle_soc is not None:
        candidates.append(s.vehicle_soc.observed_at + 900.001)
    if cfg.target_enabled and s.target_source_configured and s.battery_target_soc is not None:
        candidates.append(s.battery_target_soc.observed_at + cfg.target_max_age_s + 0.001)
    if d.next_check_at is not None:
        candidates.append(d.next_check_at)
    future = [t for t in candidates if t > s.now]
    return min(future) if future else None


@dataclass(frozen=True)
class Observation:
    decision: Decision
    evaluated: bool
    next_check_at: float | None


class Observer:
    def __init__(self, config: Config):
        self.config = config
        self.memory = Memory()
        self.last_signature = None
        self.decision = None
        self.due = None
        self.evaluations = 0
        self.events = 0
        self.last_seen_now = None

    def observe(self, snapshot: Snapshot) -> Observation:
        self.events += 1
        if not finite(snapshot.now) or snapshot.now < 0:
            self.memory = Memory(clock_fault=True)
            self.decision, self.memory = evaluate(self.config, snapshot, self.memory)
            self.evaluations += 1
            self.due = None
            return Observation(self.decision, True, None)
        key = signature(snapshot, self.config)
        backwards = self.last_seen_now is not None and snapshot.now < self.last_seen_now
        self.last_seen_now = snapshot.now
        # A rollback after a skipped duplicate also needs to reach the core.
        if backwards:
            self.memory = Memory(clock_fault=True)
        due = self.due is not None and snapshot.now >= self.due
        # Filters advance only on new coherent measurement packets, not UI/timer events.
        samples = [snapshot.grid_export_w, snapshot.ev_power_w]
        if snapshot.has_battery:
            samples.append(snapshot.battery_discharge_w)
        if self.config.soc_current_enabled:
            samples.append(snapshot.pv_power_w)
            if snapshot.discharge_limit_configured:
                samples.append(snapshot.discharge_limit_w)
        newer = (
            any((self.config.surplus_fast_tau_s, self.config.surplus_slow_tau_s))
            and self.memory.surplus_raw_w is not None
            and any(
                v is not None and abs(v - self.memory.surplus_raw_w) > 0.001
                for v in (self.memory.surplus_fast_w, self.memory.surplus_slow_w)
            )
            and all(r is not None for r in samples)
            and (
                self.memory.surplus_sample_at is None
                or min(r.observed_at for r in samples) > self.memory.surplus_sample_at
            )
        )
        changed = key != self.last_signature or self.decision is None or newer
        if changed or due or backwards:
            self.decision, self.memory = evaluate(self.config, snapshot, self.memory)
            self.evaluations += 1
            self.last_signature = key
        elif self.memory.last_available_w is not None and self.memory.power_missing_since is None:
            # A new equal-valued coherent packet refreshes age without a full
            # decision, diagnostic publication or replay record every packet.
            readings = list(samples)
            if all(r is not None and r.valid(snapshot.now, self.config.power_max_age_s, -1e6, 1e6) for r in readings):
                stamps = [r.observed_at for r in readings] + [snapshot.charger.observed_at]
                if max(stamps) - min(stamps) <= self.config.power_max_skew_s:
                    self.memory = replace(self.memory, last_power_at=min(stamps), surplus_sample_at=min(stamps))
        self.due = next_deadline(snapshot, self.config, self.decision)
        return Observation(self.decision, changed or due or backwards, self.due)
