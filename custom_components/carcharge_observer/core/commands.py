"""Offline command journal. No HTTP, HA services, scheduling or device access.

The future executor must re-evaluate safety immediately before each send.
This journal only models ownership, duplicate suppression and fresh ACKs.
"""

from dataclasses import dataclass, replace
from .policy import finite


@dataclass(frozen=True)
class Command:
    owner: str
    kind: str  # allow / current; phase deliberately unsupported
    value: bool | int

    def __post_init__(self):
        valid = (self.kind == "allow" and type(self.value) is bool) or (
            self.kind == "current" and type(self.value) is int and 6 <= self.value <= 64
        )
        if not isinstance(self.owner, str) or not self.owner or not valid:
            raise ValueError("Unsupported command or owner")


@dataclass(frozen=True)
class Pending:
    command: Command
    issued_at: float
    attempts: int = 1
    acknowledged: bool = False

    def __post_init__(self):
        if (
            not isinstance(self.command, Command)
            or not finite(self.issued_at)
            or self.issued_at < 0
            or type(self.attempts) is not int
            or self.attempts < 1
            or type(self.acknowledged) is not bool
        ):
            raise ValueError("Corrupt pending-command journal")


def prepare(
    previous: Pending | None, command: Command, now: float, retry_s: float = 60, max_attempts: int = 3
) -> tuple[Pending | None, str]:
    """Persist returned Pending BEFORE sending; transport failure is an attempt."""
    if (
        not finite(now)
        or now < 0
        or not finite(retry_s)
        or retry_s <= 0
        or type(max_attempts) is not int
        or max_attempts < 1
    ):
        raise ValueError("Invalid journal clock/retry configuration")
    if previous is None:
        return Pending(command, now), "would_send"
    if now < previous.issued_at:
        return previous, "clock_invalid"
    if previous.command.owner != command.owner:
        return previous, "owner_conflict"
    if previous.acknowledged:
        if previous.command == command:
            return previous, "already_confirmed"
        return Pending(command, now), "would_send"
    # Stop can preempt this owner's pending start/current, never the reverse.
    if command.kind == "allow" and command.value is False and command != previous.command:
        return Pending(command, now), "would_send"
    if command != previous.command:
        return previous, "pending_confirmation"
    if previous.attempts >= max_attempts:
        return previous, "attempts_exhausted"
    if now - previous.issued_at < retry_s:
        return previous, "retry_wait"
    return replace(previous, issued_at=now, attempts=previous.attempts + 1), "would_send"


def acknowledge(
    pending: Pending, value: bool | int, observed_at: float, now: float, restored: bool = False, max_age_s: float = 20
) -> Pending:
    if (
        finite(now)
        and finite(observed_at)
        and finite(max_age_s)
        and max_age_s > 0
        and restored is False
        and pending.issued_at < observed_at <= now
        and now - observed_at <= max_age_s
        and type(value) is type(pending.command.value)
        and value == pending.command.value
    ):
        return replace(pending, acknowledged=True)
    return pending
