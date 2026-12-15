"""One local, one-shot preconditioning appointment per connected Mercedes."""

import asyncio
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import time

from homeassistant.components.datetime import DateTimeEntity
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.event import (
    async_track_point_in_utc_time,
    async_track_state_change_event,
    async_track_time_interval,
)
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from . import button, departure
from .controls import ControlEntity
from .mapping import build_snapshot
from .settings import DOMAIN

LIVE = {"starting", "running", "stopping"}


def local_now():
    return dt_util.now()


def next_clock(now, value):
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
        self.cancel_timer = None
        # Separate namespace: old manufacturer requests must never turn into local starts.
        self.store = Store(entry.runtime_data.hass, 1, f"{DOMAIN}.local_climate.{entry.entry_id}.{self.pid}")
        super().__init__(entry, "dated_departure_" + self.pid, "PreCond Termin " + profile["name"])

    def _link(self):
        return departure.binding(self.hass, self.profile)

    def _key(self, link):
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
            sources = [*link[1:], self.profile["preheat_entity"], self.profile["identity_entity"]]
            self.async_on_remove(async_track_state_change_event(self.hass, sources, self._changed))
        self.async_on_remove(async_track_time_interval(self.hass, self._tick, timedelta(seconds=15)))
        self.async_on_remove(self._unschedule)
        # No catch-up starts on boot. A running, confirmed cycle retains its stop deadline.
        stage = self.record.get("stage")
        if stage == "scheduled" and self.record["start"] <= local_now().timestamp():
            await self._finish("missed", "Startzeit während Neustart verstrichen.")
        elif stage == "starting":
            await self._finish("failed", "Klimastart nach Neustart nicht eindeutig. Fahrzeug prüfen.")
        else:
            self._schedule()
            self._notify_clock()

    def _unschedule(self):
        if self.cancel_timer:
            self.cancel_timer()
            self.cancel_timer = None

    def _schedule(self):
        self._unschedule()
        stage = self.record.get("stage")
        if stage in ("scheduled", "running"):
            when = self.record["start" if stage == "scheduled" else "end"]
            self.cancel_timer = async_track_point_in_utc_time(
                self.hass, self._tick, datetime.fromtimestamp(when, timezone.utc))

    async def _changed(self, event):
        if event.data["entity_id"] == self.profile["preheat_entity"] and self.record.get("stage") in LIVE:
            await self._tick(None)
        else:
            self.async_write_ha_state()

    async def _save(self, record):
        await self.store.async_save(record)
        self.record = record
        self._schedule()
        self.async_write_ha_state()
        self._notify_clock()

    def _notify_clock(self):
        clock = getattr(self.coordinator, "departure_clocks", {}).get(self.pid)
        if clock and clock.hass:
            clock.async_write_ha_state()

    async def _finish(self, stage, detail=None):
        await self._save({"stage": stage, "detail": detail})

    def _local(self, key):
        if key in self.record:
            return datetime.fromtimestamp(self.record[key], local_now().tzinfo)
        return None

    @property
    def native_value(self):
        return self._local("end")

    def _check(self):
        link, mode = departure.check_plan(self.coordinator, self.pid)
        if mode != "off":
            raise HomeAssistantError("Ein Mercedes-Fahrzeugplan ist bereits aktiv.")
        data = self._sensor(link, "data_mode")
        if data and data.state != "push":
            raise HomeAssistantError("Mercedes-Live-Verbindung abwarten.")
        if not all(button._target(self.hass, self.profile, stop=stop) for stop in (False, True)):
            raise HomeAssistantError("Klimastart oder Klimastopp nicht verfügbar.")
        return link

    @property
    def extra_state_attributes(self):
        stage = self.record.get("stage", "off")
        reason = None
        try:
            self._check()
        except HomeAssistantError as exc:
            reason = str(exc)
        target, start = self.native_value, self._local("start")
        mode, _ = departure.read_plan(self.hass, self._link())
        return {"profile_id": self.pid, "departure_status": stage, "blocked_reason": reason,
                "scheduler": "home_assistant", "vehicle_mode": mode, "detail": self.record.get("detail"),
                "local_now": local_now().strftime("%Y-%m-%dT%H:%M"),
                "local_target": target.strftime("%Y-%m-%dT%H:%M") if target else None,
                "local_start": start.strftime("%Y-%m-%dT%H:%M") if start else None,
                "duration_min": self.record.get("minutes", self.coordinator.climate_minutes.get(self.pid, 10))}

    async def async_set_value(self, value):
        target = dt_util.as_local(value)
        async with self.guard:
            if self.record.get("stage") in LIVE:
                raise HomeAssistantError("Klimatisierung zuerst beenden.")
            now = local_now()
            validate_date(now, target)
            minutes = self.coordinator.climate_minutes.get(self.pid, 10)
            start = target.timestamp() - minutes * 60  # elapsed minutes, including across DST
            if start <= now.timestamp():
                raise HomeAssistantError("Startzeit liegt bereits zurück. Kürzere Dauer oder spätere Abfahrt wählen.")
            link = self._check()
            await self._save({"stage": "scheduled", "start": start, "end": target.timestamp(),
                              "minutes": minutes, "key": self._key(link)})

    async def set_clock(self, value):
        if value.second or value.microsecond or value.tzinfo:
            raise HomeAssistantError("Abfahrt in ganzen Minuten angeben.")
        await self.async_set_value(next_clock(local_now(), value))

    async def cancel_plan(self):
        async with self.guard:
            if self.record.get("stage") in LIVE:
                raise HomeAssistantError("Bitte Klima stoppen verwenden.")
            await self._save({})

    def _climate(self):
        row = self.hass.states.get(self.profile["preheat_entity"])
        if (row and not row.attributes.get("restored") and row.state in ("off", "on")
                and row.attributes.get("retrievalstatus", "VALID") == "VALID"
                and 0 <= time.time() - row.last_reported.timestamp() <= 120):
            return row
        return None

    def _button(self, stop):
        rt = self.coordinator
        link = self._link()
        if not link or self.record["key"] != self._key(link) or rt.closed:
            return None
        if not stop:
            self._check()
        now = time.time()
        snapshot, _, _ = build_snapshot(self.hass.states, rt.settings, rt.policy, now)
        status, target = button._check(rt, self.pid, now, snapshot.charger, stop=stop)
        return target if status == ("active" if stop else "ready") else None

    def _press_stamp(self, stop=False):
        name = button._target(self.hass, self.profile, stop=stop)
        row = self.hass.states.get(name) if name else None
        return row.state if row else None

    def _same_cycle(self, row):
        return (self._press_stamp() == self.record.get("press")
                and self._press_stamp(True) == self.record.get("stop_stamp")
                and row.state == "on"
                and (row.last_changed.timestamp() == self.record.get("changed")
                     or (self.record.get("signal_stamp") and
                         row.attributes.get("timestamp") == self.record["signal_stamp"])))

    async def _press(self, stop, now):
        rt = self.coordinator
        if (rt.lock.locked() or getattr(rt, "climate_busy", False)
                or (not stop and time.monotonic() < getattr(rt, "climate_until", 0))):
            return
        try:
            target = self._button(stop)
        except HomeAssistantError:
            target = None
        if not target:
            return
        # Persist intent before transport. No retries on timeout, error or restart.
        rt.climate_busy = True
        try:
            await self._save(self.record | {"stage": "stopping" if stop else "starting", "requested": now})
            row = self._climate()
            if (not row or self._button(stop) != target or rt.lock.locked()
                    or (stop and not self._same_cycle(row))
                    or (not stop and (row.state != "off" or local_now().timestamp() >= self.record["end"]))):
                await self._finish("failed", "Fahrzeug oder Anschluss hat sich geändert.")
                return
            previous = self._press_stamp()
            stop_stamp = self._press_stamp(True)
            rt.climate_until = time.monotonic() + 15
            sent_at = time.time()
            await self.hass.services.async_call("button", "press", {"entity_id": target}, blocking=True)
            if not stop:
                stamp = self._press_stamp()
                if not stamp or stamp in ("unknown", "unavailable") or stamp == previous:
                    await self._finish("failed", "Starttaste ohne Bestätigung. Fahrzeug prüfen.")
                    return
                await self._save(self.record | {"press": stamp, "stop_stamp": stop_stamp, "after": sent_at})
        except Exception:
            await self._finish("failed", "Mercedes-Klimabefehl fehlgeschlagen. Fahrzeug prüfen.")
        finally:
            rt.climate_busy = False

    async def _tick(self, _now):
        rt = self.coordinator
        if rt.closed or self.guard.locked():
            return
        async with self.guard:
            stage = self.record.get("stage")
            now = local_now().timestamp()
            row = self._climate()
            if stage == "scheduled" and now >= self.record["start"]:
                if now >= min(self.record["end"], self.record["start"] + 60):
                    await self._finish("missed", "Keine eindeutige Startfreigabe. Kein Start nachgeholt.")
                elif row and row.state == "on":
                    await self._finish("skipped", "Klimatisierung läuft bereits. Kein automatischer Stopp.")
                elif row:
                    await self._press(False, now)
            elif stage == "starting":
                if (self._press_stamp() != self.record.get("press")
                        or self._press_stamp(True) != self.record.get("stop_stamp")):
                    await self._finish("skipped", "Start nicht mehr eindeutig zugeordnet.")
                elif row and row.state == "on" and row.last_changed.timestamp() > self.record["after"] and now < self.record["requested"] + 120:
                    await self._save(self.record | {"stage": "running", "changed": row.last_changed.timestamp(),
                                                    "signal_stamp": row.attributes.get("timestamp")})
                elif now >= self.record["requested"] + 120:
                    await self._finish("failed", "Klimastart nicht bestätigt. Fahrzeug prüfen.")
            elif stage == "running":
                if row and row.state == "off":
                    await self._finish("done")
                elif row and not self._same_cycle(row):
                    await self._finish("skipped", "Klimatisierung wurde extern übernommen.")
                elif now >= self.record["end"] + 90:
                    await self._finish("failed", "Klimastopp nicht möglich. Fahrzeug prüfen.")
                elif row and now >= self.record["end"]:
                    await self._press(True, now)
            elif stage == "stopping":
                if row and row.state == "off":
                    await self._finish("done")
                elif now >= self.record["requested"] + 90:
                    await self._finish("failed", "Klimastopp nicht bestätigt. Fahrzeug prüfen.")
            self.async_write_ha_state()
