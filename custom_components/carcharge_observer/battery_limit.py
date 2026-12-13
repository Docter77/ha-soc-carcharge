"""An optional, journaled current-limit lease. Never guess a storage output."""
import math
from .mapping import timestamp


class BatteryLimit:
    def __init__(self, runtime, saved=None):
        self.runtime = runtime
        self.lease = saved if isinstance(saved, dict) else None
        self.error = None
        self.unavailable_since = None

    async def update(self, snapshot):
        rt = self.runtime
        entity = rt.settings.get("battery_current_output", "")
        if not entity:
            return True
        self.error = None
        manual = rt.gate.owned and rt.gate.armed and (rt.prefs["mode"] == "MAN" or getattr(getattr(rt,"preheat",None),"active",False))
        soc = snapshot.battery_soc.value if snapshot.battery_soc and snapshot.battery_soc.valid(snapshot.now, rt.policy.power_max_age_s, 0, 100) else None
        if manual and soc is None:
            # Missing RCT SOC is telemetry loss, not a confirmed reserve breach.
            return False
        climate = manual and bool(getattr(getattr(rt, "preheat", None), "active", False) and rt.prefs.get("preheat_grid"))
        floor = max(rt.prefs["battery_soc_limit"], rt.settings.get("battery_min_soc_pct", 0))
        wanted = manual and (climate or not rt.prefs["battery_use"] or soc <= floor + (2 if self.lease else 0))
        # A readable output is only needed to impose, confirm or restore a cap.
        # Brief output outages above the chosen SOC floor must not end charging.
        if not wanted and not self.lease:
            self.unavailable_since = None
            return True
        row = rt.hass.states.get(entity)
        try:
            value = float(row.state)
            if getattr(row, "attributes", {}).get("restored") or not math.isfinite(value) or value < 0 or row.attributes.get("unit_of_measurement") != "A":
                raise ValueError()
            reported = timestamp(row)
        except (ValueError, TypeError, AttributeError):
            self.unavailable_since = snapshot.now if self.unavailable_since is None else self.unavailable_since
            # Missing telemetry is a hold, never a stop or a new output intent.
            return False
        self.unavailable_since = None
        cap = rt.settings["battery_reduced_current_a"]
        self.error = None
        if self.lease and self.lease.get("entity") != entity:
            self.error = "battery_limit_identity_changed"
            return False
        if self.lease and self.lease.get("pending"):
            if abs(value-self.lease["requested"]) < .051 and reported > self.lease["sent_at"]:
                restoring = self.lease["pending"] == "restore"
                self.lease = None if restoring else self.lease | {"pending": None}
                await rt.save()
                self.error = None
            else:
                # Slow writes/readback remain a hold, without a forced-stop
                # timeout or repeated writes. Explicit Stop still passes through.
                return False
        if self.lease and abs(value-self.lease["requested"]) >= .051:
            # A confirmed external edit supersedes our restore value, not MAN.
            # Re-evaluate the reserve on the next sample, with a new journal.
            if reported <= self.lease["sent_at"]:
                return False
            self.lease = None
            await rt.save()
            return not wanted or value <= cap
        previous_lease = self.lease
        release = self.lease and (not rt.gate.owned or (rt.prefs["mode"] != "MAN" and not climate) or (manual and not wanted))
        if wanted and not self.lease and value-cap >= .051:
            self.lease = {"entity": entity, "previous": value, "requested": cap, "pending": "cap", "sent_at": snapshot.now}
        elif release:
            self.lease = self.lease | {"requested": self.lease["previous"], "pending": "restore", "sent_at": snapshot.now}
        else:
            return True
        await rt.save()  # Persist before transport; a service return is not confirmation.
        # A concurrent edit during the journal write invalidates this intent.
        latest = rt.hass.states.get(entity)
        if not latest or latest.state != row.state or latest.attributes != row.attributes:
            self.lease = previous_lease
            await rt.save()
            return False
        try:
            # Do not block Stop behind a slow inverter connection. Only fresh
            # entity feedback confirms transport, including an applied write
            # whose vendor service subsequently reports a readback error.
            await rt.hass.services.async_call("number", "set_value", {"entity_id": entity, "value": self.lease["requested"]}, blocking=False)
        except Exception as exc:
            self.lease["transport_error"] = type(exc).__name__
            await rt.save()
        return False
