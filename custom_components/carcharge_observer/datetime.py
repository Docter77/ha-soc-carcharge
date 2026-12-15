"""One dated departure per local Mercedes, with an at-most-once handoff."""

import asyncio
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import time

from homeassistant.components.datetime import DateTimeEntity
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.event import async_track_state_change_event, async_track_time_interval
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from . import departure
from .controls import ControlEntity
from .settings import DOMAIN


def local_now():
    return dt_util.now()


def next_clock(now, value):
    """The Mercedes single-departure command accepts only minutes after midnight."""
    today = datetime.combine(now.date(), value, now.tzinfo)
    return today if today > now else today + timedelta(days=1)


def validate_date(now, target):
    if (target.second or target.microsecond or target <= now
            or (target.date() - now.date()).days > 7):
        raise HomeAssistantError("Bitte eine künftige Abfahrt innerhalb der nächsten sieben Tage wählen.")
    back = target.astimezone(timezone.utc).astimezone(now.tzinfo)
    if back != target or target.replace(fold=0).utcoffset() != target.replace(fold=1).utcoffset():
        raise HomeAssistantError("Uhrzeit wegen Zeitumstellung nicht eindeutig. Bitte andere Uhrzeit wählen.")


async def async_setup_entry(hass, entry, async_add_entities):
    rt = entry.runtime_data
    if not rt.settings.get("control_enabled"):
        return
    rt.departures = {p["id"]: DatedDeparture(entry, p) for p in rt.settings["vehicle_profiles"]
                     if departure.binding(hass, p)}
    async_add_entities(list(rt.departures.values()))


class DatedDeparture(ControlEntity, DateTimeEntity):
    _attr_icon = "mdi:calendar-clock"

    def __init__(self, entry, profile):
        self.profile = profile
        self.pid = profile["id"]
        self.guard = asyncio.Lock()
        self.record = {}
        self.store = Store(entry.runtime_data.hass, 1, f"{DOMAIN}.departure.{entry.entry_id}.{self.pid}")
        super().__init__(entry, "dated_departure_" + self.pid, "PreCond Termin " + profile["name"])

    def _link(self):
        return departure.binding(self.hass, self.profile)

    def _key(self, link):
        # A reconfigured vehicle or site must never inherit a pending command.
        item = er.async_get(self.hass).async_get(link[1])
        binding_id = (item.config_entry_id, item.device_id) if item else None
        return sha256(repr((link, binding_id, self.profile.get("identity_entity"), self.profile.get("identity_value"),
                            self.profile.get("preheat_entity"), self.hass.config.time_zone)).encode()).hexdigest()

    def _sensor(self, link, suffix):
        registry = er.async_get(self.hass)
        mode = registry.async_get(link[1])
        if not mode or not mode.unique_id.endswith("_departuretimemode"):
            return None
        name = registry.async_get_entity_id("sensor", departure.DOMAIN,
                                            mode.unique_id.removesuffix("departuretimemode") + suffix)
        item = registry.async_get(name) if name else None
        if not item or item.disabled_by or item.device_id != mode.device_id or item.config_entry_id != mode.config_entry_id:
            return None
        return self.hass.states.get(name)

    async def async_added_to_hass(self):
        await super().async_added_to_hass()
        self.record = await self.store.async_load() or {}
        link = self._link()
        if link:
            self.async_on_remove(async_track_state_change_event(self.hass, list(link[1:]), self._changed))
        self.async_on_remove(async_track_time_interval(self.hass, self._tick, timedelta(seconds=30)))

    async def _changed(self, event):
        self.async_write_ha_state()

    async def _save(self, record):
        await self.store.async_save(record)
        self.record = record
        self.async_write_ha_state()

    def _target(self):
        if not self.record.get("target"):
            return None
        return datetime.fromisoformat(self.record["target"]).replace(tzinfo=local_now().tzinfo)

    def _view(self):
        now = local_now()
        link = self._link()
        mode, value = departure.read_plan(self.hass, link)
        stage = self.record.get("stage")
        target = self._target()
        if stage == "queued":
            if target <= now:
                return "expired", target
            return "queued", target
        if mode == "protected":
            return "protected", None
        if stage == "sending" and target and target > now:
            return ("sending" if self.guard.locked() else "unconfirmed"), target
        pending = stage == "sent" and target and target > now
        if pending and (not value or value != target.time()):
            return ("sent" if time.time() - self.record["sent_at"] < 120 else "unconfirmed"), target
        if mode == "planned":
            # Never turn yesterday's clock into a new confirmed date.
            row = self._sensor(link, "nextdeparturetime")
            if (row and not row.attributes.get("restored") and row.attributes.get("retrievalstatus") == "VALID"
                    and 0 <= time.time() - row.last_reported.timestamp() <= 900):
                reported = dt_util.parse_datetime(row.state)
                if reported and reported.tzinfo:
                    reported = dt_util.as_local(reported)
                    if reported > now and reported.time() == value:
                        if pending and reported.date() != target.date():
                            return "mismatch", reported
                        return "confirmed", reported
            if pending and self.record.get("key") == self._key(link):
                return "clock_confirmed", target
            return "planned", None
        if stage in ("failed", "expired"):
            return stage, target
        return mode, None

    @property
    def native_value(self):
        return self._view()[1]

    @property
    def extra_state_attributes(self):
        status, target = self._view()
        link = self._link()
        mode, clock = departure.read_plan(self.hass, link)
        reason = None
        try:
            self._check()
        except HomeAssistantError as exc:
            reason = str(exc)
        return {"profile_id": self.pid, "departure_status": status, "blocked_reason": reason,
                "local_now": local_now().isoformat(timespec="minutes")[:16],
                "local_target": target.isoformat(timespec="minutes")[:16] if target else None,
                "vehicle_time": clock.strftime("%H:%M") if clock else None,
                "vehicle_mode": mode, "detail": self.record.get("detail") if status == "failed" else None}

    def _check(self):
        link, mode = departure.check_plan(self.coordinator, self.pid)
        data = self._sensor(link, "data_mode")
        if data and data.state == "pull":
            raise HomeAssistantError("Mercedes ist im Abrufmodus. Bitte auf Live-Verbindung warten.")
        return link, mode

    async def async_set_value(self, value):
        target = dt_util.as_local(value)
        if self.guard.locked():
            raise HomeAssistantError("Auftrag in Bearbeitung.")
        async with self.guard:
            now = local_now()
            validate_date(now, target)
            link, mode = self._check()
            if self._view()[0] == "sent":
                raise HomeAssistantError("Der Auftrag wartet auf die Mercedes-Rückmeldung.")
            if target != next_clock(now, target.time()) or (target.date() != now.date()
                    and (target.hour, target.minute) == (now.hour, now.minute)):
                if mode != "off":
                    raise HomeAssistantError("Vor dem Vormerken zuerst die aktive Einzelabfahrt löschen.")
                await self._save({"stage": "queued", "target": target.replace(tzinfo=None).isoformat(),
                                  "key": self._key(link)})
                return
            await self._send(target, link, self._context)

    async def _send(self, target, link, context, *, queued=False):
        rt = self.coordinator
        # Commit before transport. Even a crash after a timeout cannot cause a replay.
        record = {"stage": "sending", "target": target.replace(tzinfo=None).isoformat(),
                  "key": self._key(link), "sent_at": time.time()}
        await self._save(record)
        try:
            now = local_now()
            if target <= now or next_clock(now, target.time()) != target:
                raise HomeAssistantError("Abfahrtszeit nicht mehr gültig.")
            await departure.request(rt, self.pid, target.time(), context, expected_link=link, require_off=queued)
        except Exception as exc:
            detail = str(exc) if type(exc) is HomeAssistantError else "Mercedes-Auftrag prüfen."
            await self._save(record | {"stage": "failed", "detail": detail})
            raise
        await self._save(record | {"stage": "sent", "sent_at": time.time()})

    async def _tick(self, _now):
        if self.coordinator.closed or self.guard.locked():
            return
        async with self.guard:
            if self.record.get("stage") != "queued":
                self.async_write_ha_state()
                return
            target, now = self._target(), local_now()
            if target <= now:
                await self._save(self.record | {"stage": "expired"})
                return
            if (next_clock(now, target.time()) != target or (target.date() != now.date()
                    and (target.hour, target.minute) == (now.hour, now.minute))):
                self.async_write_ha_state()
                return
            rt = self.coordinator
            current_mode, _ = departure.read_plan(self.hass, self._link())
            if current_mode in ("planned", "protected"):
                await self._save(self.record | {"stage": "failed", "detail": "Fahrzeugplan geändert."})
                return
            if rt.lock.locked() or getattr(rt, "climate_busy", False) or time.monotonic() < getattr(rt, "climate_until", 0):
                return
            try:
                link, mode = self._check()
            except HomeAssistantError:
                # No service has been called. Wait for fresh, unambiguous local feedback.
                self.async_write_ha_state()
                return
            if mode != "off" or self.record["key"] != self._key(link):
                await self._save(self.record | {"stage": "failed", "detail": "Fahrzeug oder Plan geändert."})
                return
            try:
                await self._send(target, link, None, queued=True)
            except HomeAssistantError:
                return  # Failed transport is recorded and never retried.

    async def set_clock(self, value, context):
        async with self.guard:
            if self.record.get("stage") == "queued":
                raise HomeAssistantError("Vorgemerkte Abfahrt zuerst löschen.")
            await departure.request(self.coordinator, self.pid, value, context)
            await self._save({})

    async def cancel_plan(self, context):
        async with self.guard:
            if self.record.get("stage") != "queued" and self._view()[0] != "expired":
                await departure.request(self.coordinator, self.pid, None, context)
            await self._save({})
