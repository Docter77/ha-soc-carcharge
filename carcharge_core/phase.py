"""Pure phase-change plan. No transport; stop/zero/phase ACK before resuming."""

from dataclasses import dataclass, replace
from math import isfinite


@dataclass(frozen=True)
class PhaseConfig:
    pv_peak_w: float = 10000
    inverter_limit_w: float = 6000
    min_current_a: int = 6
    headroom_w: float = 700
    up_delay_s: float = 180
    down_delay_s: float = 120
    min_interval_s: float = 360
    settle_s: float = 5
    timeout_s: float = 60

    def __post_init__(self):
        if any(not isfinite(v) or v < 0 for v in vars(self).values()):
            raise ValueError("Invalid phase settings")
        if (
            self.min_interval_s < 360
            or self.pv_peak_w <= 0
            or self.inverter_limit_w <= 0
            or not 6 <= self.min_current_a <= 64
        ):
            raise ValueError("Phase interval must be at least six minutes")


@dataclass(frozen=True)
class PhaseMemory:
    stage: str = "steady"
    target: int | None = None
    candidate: int | None = None
    since: float | None = None
    started: float | None = None
    last_switch: float | None = None
    zero_since: float | None = None


def phase_plan(
    c,
    m,
    *,
    now,
    phases,
    allowed,
    power_w,
    feedback_fresh,
    slow_w,
    soc,
    soc_threshold,
    inputs_fresh,
    mode="pv",
    requested=None,
):
    """Actions are proposals only. Missing power never initiates a stop/change."""

    def out(action, reason, memory=m):
        return {"action": action, "reason": reason, "target": memory.target}, memory

    if not isfinite(now) or now < 0:
        return out("hold", "clock_invalid")
    if m.stage == "fault":
        return out("hold", "phase_timeout")
    if m.stage != "steady":
        if now - m.started >= c.timeout_s:
            return out("hold", "phase_timeout", replace(m, stage="fault"))
        if not feedback_fresh:
            return out("hold", "phase_feedback_missing")
        if m.stage == "stopping":
            if allowed or power_w is None or not isfinite(power_w) or not 0 <= power_w <= 50:
                return out("stop", "phase_wait_zero", replace(m, zero_since=None))
            z = m.zero_since if m.zero_since is not None else now
            m = replace(m, zero_since=z)
            if now - z < c.settle_s:
                return out("hold", "phase_settle", m)
            return out("set_phases", "phase_change", replace(m, stage="switching", started=now))
        if phases == m.target and allowed is False:
            return out("resume", "phase_confirmed", PhaseMemory(last_switch=now))
        if allowed or power_w is None or not isfinite(power_w) or not 0 <= power_w <= 50:
            return out("stop", "phase_wait_zero")
        return out("hold", "phase_wait_ack")
    if not feedback_fresh:
        return out("hold", "phase_feedback_missing")
    if phases not in (1, 3):
        return out("hold", "phase_unknown")
    if mode != "manual" and m.last_switch is not None and now - m.last_switch < c.min_interval_s:
        return out("none", "phase_cooldown", replace(m, candidate=None, since=None))
    wanted = requested if mode == "manual" else None
    if mode == "pv":
        if not inputs_fresh or any(v is None or not isfinite(v) for v in (slow_w, soc, soc_threshold)):
            return out("none", "phase_inputs_held", replace(m, candidate=None, since=None))
        minimum3 = 3 * 230 * c.min_current_a
        # Nameplate/inverter ceiling prevents impossible 3P attempts on small PV.
        capable = min(c.pv_peak_w, c.inverter_limit_w) >= minimum3 + c.headroom_w
        if phases == 1 and capable and slow_w >= minimum3 + c.headroom_w and soc >= soc_threshold:
            wanted = 3
        elif phases == 3 and (not capable or slow_w < minimum3 + 200 or soc < soc_threshold - 2):
            wanted = 1
    if wanted not in (1, 3) or wanted == phases:
        return out("none", "phase_stable", replace(m, candidate=None, since=None))
    since = m.since if m.candidate == wanted and m.since is not None else now
    delay = 0 if mode == "manual" else c.up_delay_s if wanted == 3 else c.down_delay_s
    m = replace(m, candidate=wanted, since=since)
    if now - since < delay:
        return out("none", "phase_qualifying", m)
    return out("stop", "phase_stop_first", replace(m, stage="stopping", target=wanted, started=now, zero_since=None))
