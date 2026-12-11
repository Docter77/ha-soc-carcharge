"""Pure, deterministic decisions. Timestamps are UTC Unix seconds.

This is the deliberately narrower beta policy, not a byte-for-byte port of
the installation-specific dynamic reserve curve. Intent is never an ACK.
"""

from dataclasses import dataclass, replace
from enum import StrEnum
from math import floor, isfinite


def finite(value: object) -> bool:
    return type(value) in (float, int) and isfinite(value)


@dataclass(frozen=True)
class Reading:
    value: float
    observed_at: float
    restored: bool = False

    def valid(self, now: float, age: float, low: float, high: float) -> bool:
        return (
            finite(self.value)
            and low <= self.value <= high
            and finite(self.observed_at)
            and self.observed_at >= 0
            and 0 <= now - self.observed_at <= age
            and self.restored is False
        )


class Mode(StrEnum):
    OFF = "off"
    PV = "pv"
    MANUAL = "manual_kwh"


class Action(StrEnum):
    BLOCK = "blocked"
    WAIT = "wait"
    STOP = "stop"
    SET_CURRENT = "set_current"
    START = "start"
    NOOP = "unchanged"


@dataclass(frozen=True)
class Config:
    max_current_a: int = 16
    min_current_a: int = 6
    margin_w: float = 200
    start_delay_s: float = 60
    stop_delay_s: float = 60
    data_grace_s: float = 120
    power_max_age_s: float = 60
    charger_max_age_s: float = 20
    power_max_skew_s: float = 10
    reserve_pct: float | None = None
    reserve_restart_gap_pct: float = 2

    def __post_init__(self):
        if (
            type(self.min_current_a) is not int
            or type(self.max_current_a) is not int
            or not 6 <= self.min_current_a <= self.max_current_a <= 64
        ):
            raise ValueError("Current limits must be whole amps in 6..64")
        for value in (
            self.margin_w,
            self.start_delay_s,
            self.stop_delay_s,
            self.data_grace_s,
            self.reserve_restart_gap_pct,
            self.power_max_skew_s,
        ):
            if not finite(value) or value < 0:
                raise ValueError("Margins and durations must be finite and nonnegative")
        for value in (self.power_max_age_s, self.charger_max_age_s):
            if not finite(value) or value <= 0:
                raise ValueError("Freshness windows must be positive")
        if self.reserve_pct is not None and (
            not finite(self.reserve_pct) or not 0 <= self.reserve_pct <= 100 - self.reserve_restart_gap_pct
        ):
            raise ValueError("Reserve and restart gap must fit within 0..100 percent")


@dataclass(frozen=True)
class Charger:
    observed_at: float
    connected: bool | None
    allowed: bool | None
    current_a: int
    phases: int
    voltage_sum_v: float
    cable_limit_a: int
    hardware_limit_a: int
    error: bool | None = False
    restored: bool = False

    def valid(self, now: float, config: Config) -> bool:
        return (
            finite(self.observed_at)
            and self.observed_at >= 0
            and 0 <= now - self.observed_at <= config.charger_max_age_s
            and self.restored is False
            and type(self.connected) is bool
            and type(self.allowed) is bool
            and type(self.error) is bool
            and type(self.phases) is int
            and self.phases in (1, 3)
            and finite(self.voltage_sum_v)
            and 180 * self.phases <= self.voltage_sum_v <= 260 * self.phases
            and all(
                type(v) is int and 6 <= v <= 64 for v in (self.current_a, self.cable_limit_a, self.hardware_limit_a)
            )
        )


@dataclass(frozen=True)
class Snapshot:
    now: float
    mode: Mode
    charger: Charger
    # Positive means export. EV power includes only this charging point.
    grid_export_w: Reading | None = None
    ev_power_w: Reading | None = None
    # Positive means discharge. Required whenever a house battery exists.
    battery_discharge_w: Reading | None = None
    has_battery: bool = False
    battery_soc: Reading | None = None
    manual_current_a: int = 6
    target_kwh: float | None = None
    delivered_kwh: float | None = None
    manual_session_valid: bool = False
    owner: str = "none"  # none / carcharge / external
    restore_pending: bool = False
    # Startup/reload must be explicitly reconciled by the future adapter.
    reconciled: bool = False


@dataclass(frozen=True)
class Memory:
    last_now: float | None = None
    mode: Mode | None = None
    qualifies_since: float | None = None
    shortage_since: float | None = None
    invalid_since: float | None = None
    reserve_blocked: bool = False
    clock_fault: bool = False

    def __post_init__(self):
        for value in (self.last_now, self.qualifies_since, self.shortage_since, self.invalid_since):
            if value is not None and (not finite(value) or value < 0):
                raise ValueError("Invalid rule-memory timestamp")
        if type(self.reserve_blocked) is not bool or type(self.clock_fault) is not bool:
            raise ValueError("Invalid rule-memory flag")


@dataclass(frozen=True)
class Decision:
    action: Action
    reason: str
    current_a: int | None = None
    available_w: float | None = None
    next_check_at: float | None = None


def evaluate(config: Config, s: Snapshot, old: Memory = Memory()) -> tuple[Decision, Memory]:
    """Return an intent and new memory, with no side effects or implicit clock.

    A STOP with stale feedback means 'request stop if control ownership permits';
    it never claims the device actually stopped. No phase switching in this core.
    """
    if old.clock_fault or not finite(s.now) or s.now < 0 or (old.last_now is not None and s.now < old.last_now):
        return Decision(Action.BLOCK, "clock_invalid_reconcile_required"), Memory(clock_fault=True)
    m = replace(old, last_now=s.now, mode=s.mode)
    if old.mode != s.mode:
        m = replace(m, qualifies_since=None, shortage_since=None)

    def result(action, reason, current=None, power=None, due=None):
        return Decision(action, reason, current, power, due), m

    def stop_or_block(reason):
        nonlocal m
        m = replace(m, qualifies_since=None, shortage_since=None)
        return result(Action.STOP if s.owner == "carcharge" else Action.BLOCK, reason)

    def blocked(reason):
        nonlocal m
        m = replace(m, qualifies_since=None, shortage_since=None, invalid_since=None)
        return result(Action.BLOCK, reason)

    def invalid(reason):
        nonlocal m
        since = m.invalid_since if m.invalid_since is not None else s.now
        m = replace(m, invalid_since=since, qualifies_since=None, shortage_since=None)
        due = since + config.data_grace_s
        if s.owner == "carcharge" and s.now >= due:
            return result(Action.STOP, reason + "_stop_unconfirmed")
        return result(Action.BLOCK, reason, due=due if s.owner == "carcharge" else None)

    if s.owner not in ("none", "carcharge", "external"):
        return blocked("ownership_unknown")
    if s.owner == "external":
        return blocked("external_owner")
    if s.reconciled is not True:
        return blocked("restart_reconciliation_required")
    if s.restore_pending is not False:
        return blocked("restore_pending")
    if type(s.has_battery) is not bool:
        return blocked("battery_configuration_unknown")
    if s.mode not in tuple(Mode):
        return stop_or_block("mode_invalid")
    if s.mode == Mode.OFF:
        return stop_or_block("disabled")
    c = s.charger
    if not c.valid(s.now, config):
        return invalid("charger_feedback_invalid")
    if c.error:
        return stop_or_block("charger_fault")
    if not c.connected:
        m = replace(m, qualifies_since=None, shortage_since=None, invalid_since=None)
        return result(Action.NOOP, "unplugged")
    if c.allowed and s.owner != "carcharge":
        return blocked("running_charge_not_owned")
    if config.reserve_pct is not None:
        if not s.has_battery or s.battery_soc is None or not s.battery_soc.valid(s.now, config.power_max_age_s, 0, 100):
            return invalid("battery_soc_invalid")
        threshold = config.reserve_pct + (config.reserve_restart_gap_pct if m.reserve_blocked else 0)
        reserve_blocked = s.battery_soc.value <= config.reserve_pct or (
            m.reserve_blocked and s.battery_soc.value < threshold
        )
        m = replace(m, reserve_blocked=reserve_blocked)
        if reserve_blocked:
            m = replace(m, qualifies_since=None, shortage_since=None, invalid_since=None)
            return stop_or_block("battery_reserve")
    limit = min(config.max_current_a, c.cable_limit_a, c.hardware_limit_a)
    if limit < config.min_current_a:
        return stop_or_block("current_limit_below_minimum")
    available = None
    if s.mode == Mode.MANUAL:
        if (
            s.manual_session_valid is not True
            or not finite(s.target_kwh)
            or s.target_kwh <= 0
            or not finite(s.delivered_kwh)
            or s.delivered_kwh < 0
        ):
            return invalid("manual_session_invalid")
        if s.delivered_kwh >= s.target_kwh:
            return stop_or_block("energy_target_reached")
        if (
            type(s.manual_current_a) is not int
            or not config.min_current_a <= s.manual_current_a <= config.max_current_a
        ):
            return stop_or_block("manual_current_invalid")
        target = min(limit, s.manual_current_a)
    else:
        if (
            s.grid_export_w is None
            or not s.grid_export_w.valid(s.now, config.power_max_age_s, -1000000, 1000000)
            or s.ev_power_w is None
            or not s.ev_power_w.valid(s.now, config.power_max_age_s, 0, 50000)
        ):
            return invalid("power_data_invalid")
        discharge = 0.0
        if s.has_battery:
            if s.battery_discharge_w is None or not s.battery_discharge_w.valid(
                s.now, config.power_max_age_s, -100000, 100000
            ):
                return invalid("battery_power_invalid")
            discharge = max(0, s.battery_discharge_w.value)
        stamps = [s.grid_export_w.observed_at, s.ev_power_w.observed_at, c.observed_at]
        if s.has_battery:
            stamps.append(s.battery_discharge_w.observed_at)
        if max(stamps) - min(stamps) > config.power_max_skew_s:
            return invalid("power_samples_not_aligned")
        # Do not mistake battery discharge for sustainable PV surplus.
        available = max(0, s.grid_export_w.value + s.ev_power_w.value - discharge - config.margin_w)
        target = min(limit, floor(available / c.voltage_sum_v))
    m = replace(m, invalid_since=None)
    if target < config.min_current_a:
        m = replace(m, qualifies_since=None)
        if not c.allowed:
            m = replace(m, shortage_since=None)
            return result(Action.WAIT, "insufficient_surplus", power=available)
        since = m.shortage_since if m.shortage_since is not None else s.now
        m = replace(m, shortage_since=since)
        due = since + config.stop_delay_s
        if s.now >= due:
            return result(Action.STOP, "surplus_shortage", power=available)
        # Short cloud grace does not increase current; hardware cap remains binding.
        if c.current_a > limit:
            return result(Action.SET_CURRENT, "hardware_limit", limit, available, due)
        return result(Action.WAIT, "cloud_grace", power=available, due=due)
    m = replace(m, shortage_since=None)
    if not c.allowed and s.mode == Mode.PV:
        since = m.qualifies_since if m.qualifies_since is not None else s.now
        m = replace(m, qualifies_since=since)
        due = since + config.start_delay_s
        if s.now < due:
            return result(Action.WAIT, "qualifying_surplus", power=available, due=due)
    if target != c.current_a:
        return result(Action.SET_CURRENT, "current_target", target, available)
    if not c.allowed:
        return result(Action.START, "ready", target, available)
    m = replace(m, qualifies_since=None)
    return result(Action.NOOP, "charging", target, available)
