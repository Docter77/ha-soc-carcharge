"""Pure acknowledged output sequence. No HA, network or device access.

Caller persists journal BEFORE transport. Start is always explicit; restore only
retains ownership for a confirmed stop, never resumes charging.
"""
from dataclasses import dataclass, asdict


@dataclass(frozen=True)
class Output:
    kind: str
    value: bool | int

    def __post_init__(self):
        if not ((self.kind == "allow" and type(self.value) is bool) or
                (self.kind == "current" and type(self.value) is int and 6 <= self.value <= 64) or
                (self.kind == "phases" and type(self.value) is int and self.value in (1, 3))):
            raise ValueError("invalid_output")


class Actuator:
    def __init__(self, journal=None):
        self.owned = bool(journal and journal.get("owned") is True)
        self.armed = False
        self.pending = None
        self.zero_since = None
        self.error = "restart_requires_start" if self.owned else None
        self.status = "recovery_stop" if self.owned else "idle"
        self.last_switch = (journal or {}).get("last_switch")
        self.next_at = None
        self.exhausted = None
        self.offline = False

    def journal(self):
        return {"owned": self.owned, "pending": self.pending, "last_switch": self.last_switch}

    def start(self, s, cfg):
        if self.owned or not s.charger.valid(s.now, cfg) or s.charger.error or not s.charger.connected:
            raise ValueError("charger_not_ready")
        if s.charger.allowed or not self._zero(s, cfg):
            raise ValueError("charger_already_active")
        self.owned = self.armed = True
        self.error = None
        self.pending = None
        self.status = "starting"

    def adopt(self, s, cfg):
        """Explicit UI request to regulate an already confirmed running charge.

        No output is emitted and this intent is never recovered from storage.
        """
        if (self.owned or not s.charger.valid(s.now, cfg) or s.charger.error
                or not s.charger.connected or s.charger.allowed is not True
                or not s.ev_power_w or not s.ev_power_w.valid(s.now, cfg.charger_max_age_s, 50.01, 1000000)):
            raise ValueError("running_charge_not_confirmed")
        self.owned = self.armed = True
        self.pending = self.error = None
        self.status = "charging"

    def stop(self):
        self.exhausted = None
        self.armed = False
        self.status = "stopping" if self.owned else "idle"

    def fail(self, reason):
        self.error = reason
        self.armed = False
        self.status = "fault"

    @staticmethod
    def _zero(s, cfg):
        return bool(s.ev_power_w and s.ev_power_w.valid(s.now, cfg.charger_max_age_s, 0, 50))

    def step(self, s, cfg, *, allow, current, phases):
        self.next_at = None
        if not self.owned:
            return None
        c, now = s.charger, s.now
        if not c.valid(now, cfg):
            self.offline = True
            self.status = "feedback_missing"
            return None
        if self.offline:
            self.exhausted = None
            self.offline = False
        if c.error:
            self.fail("charger_fault")
        if not c.connected:
            self.armed = False
        allow = bool(allow and self.armed)
        limit = min(cfg.max_current_a, c.hardware_limit_a, c.cable_limit_a,
                    cfg.one_phase_max_current_a if phases == 1 else cfg.three_phase_max_current_a)
        if type(current) is not int or not cfg.min_current_a <= current <= limit or phases not in (1, 3):
            self.fail("invalid_intent")
            allow = False
        # A newer matching wallbox report acknowledges the last intent.
        if self.pending:
            p = self.pending
            actual = c.allowed if p["kind"] == "allow" else c.current_a if p["kind"] == "current" else c.phases
            if c.observed_at > p["issued_at"] and type(actual) is type(p["value"]) and actual == p["value"]:
                if p["kind"] == "phases":
                    self.last_switch = now
                self.pending = None
            elif (p["kind"] == "current" and p["value"] > min(current, limit)) or (not allow and not (p["kind"] == "allow" and p["value"] is False)):
                self.pending = None  # Explicit stop supersedes this session's intent.
            elif now >= p["issued_at"] + 20:
                if p["attempts"] >= 3:
                    self.exhausted = (p["kind"], p["value"])
                    self.fail("ack_timeout")
                    self.pending = None
                    allow = False
                else:
                    p["issued_at"] = now
                    p["attempts"] += 1
                    self.next_at = now + 20
                    return Output(p["kind"], p["value"])
            else:
                self.next_at = p["issued_at"] + 20
                self.status = "waiting_ack"
                return None
        output = None
        if not allow:
            if c.allowed:
                output = Output("allow", False)
            elif not self.armed and self._zero(s, cfg):
                self.owned = False
                self.status = "fault" if self.error else "idle"
            else:
                self.status = "waiting"
        elif c.phases != phases:
            if c.allowed:
                self.zero_since = None
                output = Output("allow", False)
            elif not self._zero(s, cfg):
                self.zero_since = None
                self.status = "waiting_zero"
            else:
                self.zero_since = self.zero_since if self.zero_since is not None else now
                if now - self.zero_since >= 5:
                    output = Output("phases", phases)
                else:
                    self.next_at = self.zero_since + 5
                    self.status = "settling"
        elif c.current_a != current:
            self.zero_since = None
            output = Output("current", current)
        elif not c.allowed:
            self.zero_since = None
            output = Output("allow", True)
        else:
            self.zero_since = None
            self.status = "charging"
        if output and self.exhausted == (output.kind, output.value):
            self.status = "fault"
            return None
        if output:
            self.pending = {**asdict(output), "issued_at": now, "attempts": 1}
            self.next_at = now + 20
            self.status = "waiting_ack"
        return output
