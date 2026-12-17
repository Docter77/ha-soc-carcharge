"""Event-only observation. No polling, network clients or HA service calls."""

from collections import deque
from dataclasses import asdict, replace
import asyncio
from datetime import datetime, timezone

from homeassistant.core import callback
from homeassistant.helpers.event import async_call_later, async_track_point_in_utc_time, async_track_state_change_event
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator
from homeassistant.helpers.storage import Store
import logging

from .core.observer import Observer
from .mapping import build_snapshot, target_settings
from .settings import VERSION, config, source_ids
from .settings import DOMAIN
from .core.preferences import load_preferences, updated_preferences, current_limit
from .core.vehicles import resolve
from .mapping import scalar, state, timestamp
from .telemetry import telemetry, vehicle_readings
from .core.metrics import PowerMetrics

LOGGER = logging.getLogger(__name__)


class Runtime(DataUpdateCoordinator):
    def __init__(self, hass, entry, settings):
        super().__init__(hass, LOGGER, name="CarCharge Observer", config_entry=entry, update_interval=None)
        self.settings = settings
        self.entry = entry
        self.store = Store(hass, 1, f"{DOMAIN}.control.{entry.entry_id}")
        self.prefs, self.vehicle_targets = load_preferences(settings, {}, default_mode="AUTO")
        self.lock = asyncio.Lock()
        self._saved = {}
        self.metrics = PowerMetrics()
        self.policy = config(settings)
        self.observer = Observer(self.policy)
        self.records = deque(maxlen=256)
        self.source_events = 0
        self.batches = 0
        self._unsubscribe = self._batch_cancel = self._expiry_cancel = None
        self.stopped = False

    async def initialize(self):
        self._saved = await self.store.async_load() or {}
        self.prefs, self.vehicle_targets = load_preferences(self.settings, self._saved, default_mode="AUTO")
        self.start()

    async def preference(self, key, value):
        async with self.lock:
            previous = self.prefs, self.vehicle_targets
            auto_vehicle = (self.data or {}).get("vehicle_id") if key == "vehicle_target" and self.prefs["vehicle"] == "auto" else None
            if key == "vehicle_target" and self.prefs["vehicle"] == "auto" and not auto_vehicle:
                raise ValueError("vehicle_identity_missing")
            self.prefs, self.vehicle_targets = updated_preferences(
                self.settings, self.prefs, self.vehicle_targets, key, value
            )
            if auto_vehicle:
                self.vehicle_targets[auto_vehicle] = value
            try:
                await self.store.async_save(self._saved | {"prefs": self.prefs, "vehicle_targets": self.vehicle_targets})
            except Exception:
                self.prefs, self.vehicle_targets = previous
                raise
        self._evaluate()

    @callback
    def start(self):
        sources = set(source_ids(self.settings))
        for profile in self.settings["vehicle_profiles"]:
            sources.update(profile[key] for key in ("soc_entity", "identity_entity") if profile[key])
        self._unsubscribe = async_track_state_change_event(self.hass, list(sources), self._event)
        self._evaluate()

    @callback
    def _event(self, event):
        if self.stopped:
            return
        self.source_events += 1
        # A burst is coalesced once; later events cannot postpone the first batch.
        if self._batch_cancel is None:
            self._batch_cancel = async_call_later(self.hass, 0.25, self._batch)

    @callback
    def _batch(self, _):
        self._batch_cancel = None
        self._evaluate()

    @callback
    def _expire(self, _):
        self._expiry_cancel = None
        self._evaluate()

    @callback
    def _evaluate(self):
        if self.stopped:
            return
        self.batches += 1
        now = datetime.now(timezone.utc).timestamp()
        self.policy = replace(
            config(self.settings), max_current_a=current_limit(self.settings, self.prefs),
            current_change_delay_s=self.prefs["current_delay"],
            target_soc_pct=self.prefs["house_target"],
            reserve_pct=self.prefs["reserve"] if self.settings["battery_soc_entity"] else None,
        )
        self.observer.config = self.policy
        snapshot, issues, existing = build_snapshot(self.hass.states, target_settings(self.settings, self.prefs), self.policy, now)
        snapshot = replace(snapshot, user_current_limit_a=int(self.prefs["current"]))
        detected = []
        for profile in self.settings["vehicle_profiles"]:
            if not profile.get("identity_is_wallbox_specific", True):
                continue
            try:
                row = state(self.hass.states, profile["identity_entity"])
                if 0 <= now - timestamp(row) <= 120 and row.state == profile["identity_value"]:
                    detected.append(profile["id"])
            except ValueError:
                pass
        profile_id = None
        try:
            profile_id = resolve(self.settings["vehicle_profiles"], self.prefs["vehicle"], detected).profile_id
        except ValueError:
            pass
        profile = next((p for p in self.settings["vehicle_profiles"] if p["id"] == profile_id), None)
        vehicle = None
        if profile and profile["soc_entity"]:
            try:
                vehicle = scalar(self.hass.states, profile["soc_entity"], now, 900, 0, 100, "%")
            except ValueError:
                pass
        before = asdict(self.observer.memory)
        result = self.observer.observe(snapshot)
        d = result.decision
        if self.settings["record_replay"] and result.evaluated:
            self.records.append(
                {
                    "schema": 2,
                    "config": asdict(self.policy),
                    "memory_before": before,
                    "snapshot": asdict(snapshot),
                    "decision": asdict(d),
                }
            )
        if existing is None or d.current_a is None:
            comparison = "not_comparable"
        else:
            comparison = "same_target" if existing == d.current_a else "different_policy_review"
        data = {
            "action": d.action.value,
            "reason": d.reason,
            "proposed_current": d.current_a,
            "actual_current": snapshot.charger.current_a if snapshot.charger.valid(now, self.policy) else None,
            "available_power": d.available_w,
            "comparison": comparison,
            "existing_target": existing,
            "issues": list(issues),
            "observation_only": True,
            "preferences_available": True,
            "prefs": dict(self.prefs) | {"vehicle_target": self.vehicle_targets.get(profile_id, self.prefs["vehicle_target"])},
            "vehicles": vehicle_readings(self.hass, self.settings, self.vehicle_targets, now),
            "vehicle_id": profile_id,
            "vehicle_soc": vehicle.value if vehicle else None,
            "vehicle_soc_configured": bool(profile and profile["soc_entity"]),
            "telemetry": telemetry(snapshot, self.policy, self.hass, self.settings),
            "has_battery": snapshot.has_battery,
            "external_target": snapshot.target_source_configured,
            "armed": False,
            "owned": False,
            "full_battery_active": self.observer.memory.full_battery_active,
            "reserve_blocked": self.observer.memory.reserve_blocked,
            "current_target_pending": self.observer.memory.current_target_a,
            "next_check_at": d.next_check_at,
            **{
                k: getattr(self.observer.memory, k)
                for k in (
                    "current_stage_start_pct",
                    "current_stage_mid_pct",
                    "current_stage_full_pct",
                    "physical_budget_w",
                    "surplus_raw_w",
                    "surplus_fast_w",
                    "surplus_slow_w",
                    "pv_on_w",
                    "pv_off_w",
                    "effective_target_pct",
                )
            },
            "target_input_pct": snapshot.battery_target_soc.value
            if snapshot.battery_target_soc
            else self.policy.target_soc_pct
            if not snapshot.target_source_configured
            else None,
            "data_held": self.observer.memory.power_missing_since is not None,
        }
        mem = self.observer.memory
        data["pv_command"] = (
            "OFF"
            if d.reason in ("unplugged", "disabled", "battery_reserve", "physical_power_limit")
            else "HOLD"
            if mem.power_missing_since is not None
            else "ON"
            if mem.full_battery_active
            else ("ON" if mem.surplus_slow_w >= mem.pv_on_w else "OFF" if mem.surplus_slow_w < mem.pv_off_w else "HOLD")
            if mem.surplus_slow_w is not None and mem.pv_on_w is not None and mem.pv_off_w is not None
            else "OFF"
            if d.action.value in ("blocked", "stop")
            else "—"
        )
        # No diagnostic timestamp/counter churn every telemetry packet.
        data.update(self.metrics.update(snapshot, self.policy))
        if data != self.data:
            self.async_set_updated_data(data)
        if self._expiry_cancel:
            self._expiry_cancel()
            self._expiry_cancel = None
        if result.next_check_at is not None:
            self._expiry_cancel = async_track_point_in_utc_time(
                self.hass, self._expire, datetime.fromtimestamp(result.next_check_at, timezone.utc)
            )

    @callback
    def stop(self):
        self.stopped = True
        for field in ("_unsubscribe", "_batch_cancel", "_expiry_cancel"):
            cancel = getattr(self, field)
            if cancel:
                cancel()
                setattr(self, field, None)
        self.records.clear()

    def diagnostics(self):
        return {
            "observation_only": True,
            "policy": asdict(self.policy),
            "target_mode": self.settings["target_mode"],
            "version": VERSION,
            "status": self.data,
            "counters": {
                "source_events": self.source_events,
                "batches": self.batches,
                "core_evaluations": self.observer.evaluations,
            },
            "recording_enabled": self.settings["record_replay"],
            "record_capacity": 256,
            "records": list(self.records),
        }
