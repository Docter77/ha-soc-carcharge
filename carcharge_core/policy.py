"""Pure, deterministic decisions. Timestamps are UTC Unix seconds.

Optional target-SOC curves and current stages are vendor-neutral model rules.
Intent is never an ACK; this module has no actuator capability.
"""

from dataclasses import dataclass, replace
from enum import StrEnum
from math import floor, isfinite
from .target import curve, smooth, surplus
from .current import soc_stages, current_target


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
    MANUAL = "manual_kwh"  # Legacy replay only, not a public charging goal.
    MANUAL_SOC = "manual_soc"
    MANUAL_DIRECT = "manual_direct"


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
    full_battery_soc_pct: float | None = None
    full_battery_release_gap_pct: float = 2
    current_change_delay_s: float = 0
    soc_current_enabled: bool = False
    one_phase_max_current_a: int = 16
    three_phase_max_current_a: int = 16
    inverter_ac_limit_w: float = 6000
    battery_discharge_limit_w: float = 0
    pv_power_is_dc: bool = False
    pv_conversion_efficiency: float = 1
    target_enabled: bool = False
    target_soc_pct: float = 70
    target_offset_pct: float = 0
    battery_min_soc_pct: float = 10
    battery_max_soc_pct: float = 100
    curve_scale: float = 1
    battery_charge_limit_w: float = 6000
    target_max_age_s: float = 900
    surplus_fast_tau_s: float = 0
    surplus_slow_tau_s: float = 0
    battery_power_is_dc: bool = False
    battery_conversion_efficiency: float = 1

    def __post_init__(self):
        if type(self.soc_current_enabled) is not bool or type(self.pv_power_is_dc) is not bool:
            raise ValueError("Invalid current policy")
        if self.soc_current_enabled and not self.target_enabled:
            raise ValueError("SOC current rules require target curve")
        if any(
            type(x) is not int or not 6 <= x <= 64
            for x in (self.one_phase_max_current_a, self.three_phase_max_current_a)
        ):
            raise ValueError("Invalid phase current limits")
        if (
            not finite(self.inverter_ac_limit_w)
            or not 100 <= self.inverter_ac_limit_w <= 1000000
            or not finite(self.battery_discharge_limit_w)
            or not 0 <= self.battery_discharge_limit_w <= 100000
        ):
            raise ValueError("Invalid installation power limits")
        if not finite(self.pv_conversion_efficiency) or not 0.5 <= self.pv_conversion_efficiency <= 1:
            raise ValueError("Invalid PV conversion efficiency")
        if type(self.target_enabled) is not bool or type(self.battery_power_is_dc) is not bool:
            raise ValueError("Invalid target or battery measurement mode")
        curve(
            50,
            self.target_soc_pct,
            self.target_offset_pct,
            self.battery_min_soc_pct,
            self.battery_max_soc_pct,
            self.curve_scale,
            self.battery_charge_limit_w,
        )
        if not finite(self.target_max_age_s) or self.target_max_age_s <= 0:
            raise ValueError("Target freshness must be positive")
        if not finite(self.battery_conversion_efficiency) or not 0.5 <= self.battery_conversion_efficiency <= 1:
            raise ValueError("Battery efficiency must be .5..1")
        if (
            any(not finite(v) or not 0 <= v <= 3600 for v in (self.surplus_fast_tau_s, self.surplus_slow_tau_s))
            or self.surplus_fast_tau_s > self.surplus_slow_tau_s
        ):
            raise ValueError("Fast filter must not be slower than Slow")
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
            self.full_battery_release_gap_pct,
            self.current_change_delay_s,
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
        if self.full_battery_soc_pct is not None and (
            not finite(self.full_battery_soc_pct)
            or not 0 < self.full_battery_release_gap_pct < self.full_battery_soc_pct <= 100
            or (
                self.reserve_pct is not None
                and self.full_battery_soc_pct - self.full_battery_release_gap_pct
                <= self.reserve_pct + self.reserve_restart_gap_pct
            )
        ):
            raise ValueError("Full-battery release must stay above reserve restart")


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
    # Optional dynamic target. Configured-but-missing must never use static fallback.
    battery_target_soc: Reading | None = None
    target_source_configured: bool = False
    pv_power_w: Reading | None = None
    discharge_limit_w: Reading | None = None
    discharge_limit_configured: bool = False
    vehicle_soc: Reading | None = None
    vehicle_target_soc: float = 80
    vehicle_soc_configured: bool = False
    # Operating preference, separate from immediate physical safety limits.
    user_current_limit_a: int | None = None


@dataclass(frozen=True)
class Memory:
    last_now: float | None = None
    mode: Mode | None = None
    qualifies_since: float | None = None
    shortage_since: float | None = None
    invalid_since: float | None = None
    reserve_blocked: bool = False
    clock_fault: bool = False
    last_available_w: float | None = None
    last_power_at: float | None = None
    power_missing_since: float | None = None
    full_battery_active: bool = False
    current_target_a: int | None = None
    current_target_since: float | None = None
    surplus_raw_w: float | None = None
    surplus_fast_w: float | None = None
    surplus_slow_w: float | None = None
    surplus_sample_at: float | None = None
    pv_on_w: float | None = None
    pv_off_w: float | None = None
    effective_target_pct: float | None = None
    current_stage_start_pct: float | None = None
    current_stage_mid_pct: float | None = None
    current_stage_full_pct: float | None = None
    physical_budget_w: float | None = None

    def __post_init__(self):
        for value in (
            self.surplus_raw_w,
            self.surplus_fast_w,
            self.surplus_slow_w,
            self.pv_on_w,
            self.pv_off_w,
            self.effective_target_pct,
        ):
            if value is not None and not finite(value):
                raise ValueError("Invalid surplus memory")
        for value in (
            self.surplus_sample_at,
            self.last_now,
            self.qualifies_since,
            self.shortage_since,
            self.invalid_since,
            self.last_power_at,
            self.power_missing_since,
            self.current_target_since,
        ):
            if value is not None and (not finite(value) or value < 0):
                raise ValueError("Invalid rule-memory timestamp")
        if any(type(v) is not bool for v in (self.reserve_blocked, self.clock_fault, self.full_battery_active)):
            raise ValueError("Invalid rule-memory flag")
        if self.last_available_w is not None and (not finite(self.last_available_w) or self.last_available_w < 0):
            raise ValueError("Invalid held power")
        if self.current_target_a is not None and (
            type(self.current_target_a) is not int or not 6 <= self.current_target_a <= 64
        ):
            raise ValueError("Invalid pending current")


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
        m = replace(
            m,
            qualifies_since=None,
            shortage_since=None,
            last_available_w=None,
            last_power_at=None,
            power_missing_since=None,
            full_battery_active=False,
            surplus_raw_w=None,
            surplus_fast_w=None,
            surplus_slow_w=None,
            surplus_sample_at=None,
            pv_on_w=None,
            pv_off_w=None,
            effective_target_pct=None,
            current_stage_start_pct=None,
            current_stage_mid_pct=None,
            current_stage_full_pct=None,
            physical_budget_w=None,
            current_target_a=None,
            current_target_since=None,
        )

    def result(action, reason, current=None, power=None, due=None):
        return Decision(action, reason, current, power, due), m

    def stop_or_block(reason):
        nonlocal m
        m = replace(m, qualifies_since=None, shortage_since=None, current_target_a=None, current_target_since=None)
        return result(Action.STOP if s.owner == "carcharge" else Action.BLOCK, reason)

    def blocked(reason):
        nonlocal m
        m = replace(
            m,
            qualifies_since=None,
            shortage_since=None,
            invalid_since=None,
            current_target_a=None,
            current_target_since=None,
        )
        return result(Action.BLOCK, reason)

    def invalid(reason):
        nonlocal m
        since = m.invalid_since if m.invalid_since is not None else s.now
        m = replace(
            m,
            invalid_since=since,
            qualifies_since=None,
            shortage_since=None,
            current_target_a=None,
            current_target_since=None,
        )
        due = since + config.data_grace_s
        if s.owner == "carcharge" and s.now >= due:
            return result(Action.STOP, reason + "_stop_unconfirmed")
        return result(Action.BLOCK, reason, due=due if s.owner == "carcharge" else None)

    def hold_power(reason):
        """Missing energy inputs never send STOP or extend a shortage timer.

        Retain the last coherent budget indefinitely, but do not extrapolate it
        into a new start/increase. The confirmed charging state stays untouched.
        Device feedback/errors and known reserve violations remain independent.
        """
        nonlocal m
        since = m.power_missing_since if m.power_missing_since is not None else s.now
        m = replace(
            m,
            power_missing_since=since,
            invalid_since=None,
            qualifies_since=None,
            shortage_since=None,
            current_target_a=None,
            current_target_since=None,
        )
        base = m.last_power_at if m.last_power_at is not None else since
        due = base + config.data_grace_s
        notice = s.now >= due
        held_reason = reason + ("_held_notice" if notice else "_held")
        cap = min(config.max_current_a, s.charger.cable_limit_a, s.charger.hardware_limit_a)
        if s.charger.allowed and s.charger.current_a > cap:
            return result(Action.SET_CURRENT, "hardware_limit", cap, m.last_available_w, due if not notice else None)
        return result(Action.NOOP, held_reason, power=m.last_available_w, due=due if not notice else None)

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
        m = replace(
            m,
            qualifies_since=None,
            shortage_since=None,
            invalid_since=None,
            last_available_w=None,
            last_power_at=None,
            power_missing_since=None,
            full_battery_active=False,
            surplus_raw_w=None,
            surplus_fast_w=None,
            surplus_slow_w=None,
            surplus_sample_at=None,
            pv_on_w=None,
            pv_off_w=None,
            effective_target_pct=None,
            current_stage_start_pct=None,
            current_stage_mid_pct=None,
            current_stage_full_pct=None,
            physical_budget_w=None,
            current_target_a=None,
            current_target_since=None,
        )
        return result(Action.NOOP, "unplugged")
    if c.allowed and s.owner != "carcharge":
        return blocked("running_charge_not_owned")
    limit = min(config.max_current_a, c.cable_limit_a, c.hardware_limit_a)
    if limit < config.min_current_a:
        return stop_or_block("current_limit_below_minimum")
    if s.user_current_limit_a is not None and (
        type(s.user_current_limit_a) is not int
        or not config.min_current_a <= s.user_current_limit_a <= config.max_current_a
    ):
        return stop_or_block("user_current_limit_invalid")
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
    if s.mode in (Mode.MANUAL_SOC, Mode.MANUAL_DIRECT):
        if s.mode == Mode.MANUAL_SOC:
            if (
                s.vehicle_soc_configured is not True
                or not finite(s.vehicle_target_soc)
                or not 1 <= s.vehicle_target_soc <= 100
            ):
                return blocked("vehicle_soc_target_invalid")
            if s.vehicle_soc is None or not s.vehicle_soc.valid(s.now, 900, 0, 100):
                return hold_power("vehicle_soc_invalid")
            if s.vehicle_soc.value >= s.vehicle_target_soc:
                return stop_or_block("vehicle_soc_target_reached")
        elif s.vehicle_soc_configured:
            return blocked("vehicle_soc_target_required")
        if (
            type(s.manual_current_a) is not int
            or not config.min_current_a <= s.manual_current_a <= config.max_current_a
        ):
            return stop_or_block("manual_current_invalid")
    if config.reserve_pct is not None:
        if not s.has_battery or s.battery_soc is None or not s.battery_soc.valid(s.now, config.power_max_age_s, 0, 100):
            return hold_power("battery_soc_invalid")
        threshold = config.reserve_pct + (config.reserve_restart_gap_pct if m.reserve_blocked else 0)
        reserve_blocked = s.battery_soc.value <= config.reserve_pct or (
            m.reserve_blocked and s.battery_soc.value < threshold
        )
        m = replace(m, reserve_blocked=reserve_blocked)
        if reserve_blocked:
            m = replace(m, qualifies_since=None, shortage_since=None, invalid_since=None)
            return stop_or_block("battery_reserve")
    if s.mode == Mode.PV and config.full_battery_soc_pct is not None:
        if not s.has_battery or s.battery_soc is None or not s.battery_soc.valid(s.now, config.power_max_age_s, 0, 100):
            return hold_power("battery_soc_invalid")
        full = (
            s.battery_soc.value >= config.full_battery_soc_pct
            or m.full_battery_active
            and s.battery_soc.value > config.full_battery_soc_pct - config.full_battery_release_gap_pct
        )
        m = replace(m, full_battery_active=full)
    else:
        m = replace(m, full_battery_active=False)
    thresholds = None
    if s.mode == Mode.PV and config.target_enabled:
        if not s.has_battery or s.battery_soc is None or not s.battery_soc.valid(s.now, config.power_max_age_s, 0, 100):
            return hold_power("battery_soc_invalid")
        target_soc = config.target_soc_pct
        if s.target_source_configured:
            if s.battery_target_soc is None or not s.battery_target_soc.valid(s.now, config.target_max_age_s, 0, 1000):
                return hold_power("battery_target_invalid")
            target_soc = s.battery_target_soc.value
        thresholds = curve(
            s.battery_soc.value,
            target_soc,
            config.target_offset_pct,
            config.battery_min_soc_pct,
            config.battery_max_soc_pct,
            config.curve_scale,
            config.battery_charge_limit_w,
        )
        m = replace(
            m,
            pv_on_w=thresholds["pv_on_w"],
            pv_off_w=thresholds["pv_off_w"],
            effective_target_pct=thresholds["target_effective_pct"],
        )
    available = None
    if s.mode in (Mode.MANUAL, Mode.MANUAL_SOC, Mode.MANUAL_DIRECT):
        target = min(limit, s.manual_current_a)
        if s.mode != Mode.MANUAL:  # Archived kWh replays retain their original semantics.
            target = min(target, config.one_phase_max_current_a if c.phases == 1 else config.three_phase_max_current_a)
    else:
        if (
            s.grid_export_w is None
            or not s.grid_export_w.valid(s.now, config.power_max_age_s, -1000000, 1000000)
            or s.ev_power_w is None
            or not s.ev_power_w.valid(s.now, config.power_max_age_s, 0, 50000)
        ):
            return hold_power("power_data_invalid")
        discharge = 0.0
        if s.has_battery:
            if s.battery_discharge_w is None or not s.battery_discharge_w.valid(
                s.now, config.power_max_age_s, -100000, 100000
            ):
                return hold_power("battery_power_invalid")
            discharge = s.battery_discharge_w.value
        pv_ac = discharge_cap = None
        if config.soc_current_enabled:
            if s.pv_power_w is None or not s.pv_power_w.valid(s.now, config.power_max_age_s, 0, 1000000):
                return hold_power("pv_power_invalid")
            pv_ac = s.pv_power_w.value * (config.pv_conversion_efficiency if config.pv_power_is_dc else 1)
            discharge_cap = config.battery_discharge_limit_w
            if s.discharge_limit_configured:
                if s.discharge_limit_w is None or not s.discharge_limit_w.valid(
                    s.now, config.power_max_age_s, 0, 100000
                ):
                    return hold_power("battery_limit_invalid")
                discharge_cap = min(discharge_cap, s.discharge_limit_w.value)
            if s.battery_soc.value <= config.battery_min_soc_pct:
                discharge_cap = 0
        stamps = [s.grid_export_w.observed_at, s.ev_power_w.observed_at, c.observed_at]
        if s.has_battery:
            stamps.append(s.battery_discharge_w.observed_at)
        if config.soc_current_enabled:
            stamps.append(s.pv_power_w.observed_at)
            if s.discharge_limit_configured:
                stamps.append(s.discharge_limit_w.observed_at)
        if max(stamps) - min(stamps) > config.power_max_skew_s:
            return hold_power("power_samples_not_aligned")
        raw = surplus(
            s.grid_export_w.value,
            s.ev_power_w.value,
            discharge,
            config.battery_power_is_dc,
            config.battery_conversion_efficiency,
        )
        if config.soc_current_enabled and pv_ac - raw < -100:
            return hold_power("power_balance_invalid")
        # Legacy fixed-reserve mode leaves current battery charging with the battery.
        if not config.target_enabled:
            raw = s.grid_export_w.value + s.ev_power_w.value - max(0, discharge)
        sample = min(stamps)
        if m.surplus_sample_at is None or sample > m.surplus_sample_at:
            elapsed = 0 if m.surplus_sample_at is None else sample - m.surplus_sample_at
            # Never smooth across a missing interval as if it were measured energy.
            rebase = m.power_missing_since is not None or elapsed > config.power_max_age_s
            fast = smooth(None if rebase else m.surplus_fast_w, raw, elapsed, config.surplus_fast_tau_s)
            slow = smooth(None if rebase else m.surplus_slow_w, raw, elapsed, config.surplus_slow_tau_s)
            m = replace(m, surplus_raw_w=raw, surplus_fast_w=fast, surplus_slow_w=slow, surplus_sample_at=sample)
        available = max(0, m.surplus_fast_w - config.margin_w)
        m = replace(m, last_available_w=available, last_power_at=sample, power_missing_since=None)
        target = min(limit, floor(available / c.voltage_sum_v))
        if thresholds is not None:
            gate = (
                m.surplus_slow_w >= thresholds["pv_off_w"] if c.allowed else m.surplus_slow_w >= thresholds["pv_on_w"]
            )
            target = max(config.min_current_a, target) if gate else 0
        elif m.surplus_slow_w - config.margin_w < config.min_current_a * c.voltage_sum_v:
            target = 0
        if m.full_battery_active:
            target = max(config.min_current_a, target)
        if config.soc_current_enabled and target >= config.min_current_a:
            stages = soc_stages(
                target_soc, config.target_offset_pct, config.battery_min_soc_pct, config.battery_max_soc_pct
            )
            house = pv_ac - raw
            target, physical = current_target(
                m.surplus_fast_w,
                s.battery_soc.value,
                stages,
                c.phases,
                c.voltage_sum_v,
                config.min_current_a,
                limit,
                config.one_phase_max_current_a,
                config.three_phase_max_current_a,
                pv_ac,
                max(0, house),
                config.inverter_ac_limit_w,
                discharge_cap,
                config.margin_w,
            )
            m = replace(
                m,
                current_stage_start_pct=stages[1],
                current_stage_mid_pct=stages[2],
                current_stage_full_pct=stages[3],
                physical_budget_w=physical,
            )
            if target < config.min_current_a:
                return stop_or_block("physical_power_limit")
    if s.user_current_limit_a is not None:
        target = min(target, s.user_current_limit_a)
    m = replace(m, invalid_since=None)
    if target < config.min_current_a:
        m = replace(m, qualifies_since=None, current_target_a=None, current_target_since=None)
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
    if (
        thresholds is not None
        and c.allowed
        and not m.full_battery_active
        and thresholds["pv_off_w"] <= m.surplus_slow_w < thresholds["pv_on_w"]
    ):
        m = replace(m, current_target_a=None, current_target_since=None, qualifies_since=None)
        return result(
            Action.SET_CURRENT if c.current_a != config.min_current_a else Action.NOOP,
            "soc_target_hold_minimum",
            config.min_current_a,
            available,
        )
    if not c.allowed and s.mode == Mode.PV:
        since = m.qualifies_since if m.qualifies_since is not None else s.now
        m = replace(m, qualifies_since=since)
        due = since + config.start_delay_s
        if s.now < due:
            return result(Action.WAIT, "qualifying_surplus", power=available, due=due)
    if target != c.current_a:
        if c.current_a > limit:
            m = replace(m, current_target_a=None, current_target_since=None)
            return result(Action.SET_CURRENT, "hardware_limit", limit, available)
        if c.allowed and config.current_change_delay_s > 0:
            since = m.current_target_since if m.current_target_a == target else None
            since = s.now if since is None else since
            m = replace(m, current_target_a=target, current_target_since=since)
            due = since + config.current_change_delay_s
            if s.now < due:
                return result(Action.WAIT, "current_stabilizing", power=available, due=due)
        m = replace(m, current_target_a=None, current_target_since=None)
        return result(Action.SET_CURRENT, "current_target", target, available)
    m = replace(m, current_target_a=None, current_target_since=None)
    if not c.allowed:
        return result(Action.START, "ready", target, available)
    m = replace(m, qualifies_since=None)
    return result(Action.NOOP, "charging_full_battery" if m.full_battery_active else "charging", target, available)
