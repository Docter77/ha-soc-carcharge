"""Opt-in entity adapter. Event/deadline driven, never enabled by installation."""

import asyncio
from dataclasses import replace
from datetime import datetime, timezone
import logging
from homeassistant.core import callback
from homeassistant.helpers.event import async_call_later, async_track_state_change_event
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator
from .core.actuation import Actuator
from .core.vehicles import resolve
from .mapping import state, timestamp
from .core.policy import Mode, Memory, Action, evaluate
from .core.observer import next_deadline
from .core.target import curve
from .mapping import build_snapshot, scalar
from .settings import config, source_ids, DOMAIN
from .outputs import check_outputs, output_call

LOG = logging.getLogger(__name__)
PREFS = {
    "mode": "MAN",
    "phase": "AUTO",
    "current": 6,
    "vehicle_target": 80,
    "house_target": 70,
    "reserve": 30,
    "vehicle": "auto",
}


class ActiveRuntime(DataUpdateCoordinator):
    def __init__(self, hass, entry, settings):
        super().__init__(hass, LOG, name="SCC control", config_entry=entry, update_interval=None)
        self.entry = entry
        self.settings = settings
        self.policy = config(settings)
        self.prefs = PREFS | {"house_target": settings["target_soc_pct"], "reserve": settings["reserve_pct"]}
        self.store = Store(hass, 1, f"{DOMAIN}.control.{entry.entry_id}")
        self.gate = Actuator()
        self.memory = Memory()
        self.lock = asyncio.Lock()
        self.task = None
        self.dirty = False
        self.closed = False
        self.cancel = self.unsubscribe = None
        self.candidate = self.candidate_since = self.phase_target = None
        self.fault = None
        self.vehicle_lock = None

    async def initialize(self):
        check_outputs(self.hass, self.settings, self.entry.entry_id)
        if not self.settings["vehicle_profiles"]:
            self.prefs["vehicle"] = "none"
        saved = await self.store.async_load() or {}
        for k, v in saved.get("prefs", {}).items():
            try:
                self._validate_pref(k, v)
                self.prefs[k] = v
            except ValueError:
                pass
        if self.prefs["reserve"] > self.prefs["house_target"] - 5:
            self.prefs["reserve"] = max(0, self.prefs["house_target"] - 5)
        self.gate = Actuator(saved.get("journal"))
        leases = self.hass.data.setdefault(DOMAIN + "_leases", {})
        ids = [self.settings[k] for k in ("allow_output", "current_output", "phase_output")]
        if any(x in leases and leases[x] != self.entry.entry_id for x in ids):
            raise ValueError("output_already_owned")
        for x in ids:
            leases[x] = self.entry.entry_id
        sources = set(source_ids(self.settings)) | set(ids)
        for p in self.settings["vehicle_profiles"]:
            if p["soc_entity"]:
                sources.add(p["soc_entity"])
            if p["identity_entity"]:
                sources.add(p["identity_entity"])
        self.unsubscribe = async_track_state_change_event(self.hass, list(sources), self._changed)
        self.schedule()

    def _validate_pref(self, key, value):
        if key == "vehicle":
            if value not in {"auto", "none"} | {p["id"] for p in self.settings["vehicle_profiles"]}:
                raise ValueError("unknown_vehicle")
            return
        if key == "mode" and value in ("MAN", "AUTO") or key == "phase" and value in ("1 PH", "3 PH", "AUTO"):
            return
        if key not in ("current", "vehicle_target", "house_target", "reserve") or type(value) not in (float, int):
            raise ValueError("invalid_preference")
        low, high, step = {
            "current": (6, self.settings["max_current_a"], 1),
            "vehicle_target": (10, 100, 10),
            "house_target": (20, 90, 1),
            "reserve": (0, 85, 1),
        }[key]
        if not low <= value <= high or value % step:
            raise ValueError("invalid_preference")

    async def preference(self, key, value):
        self._validate_pref(key, value)
        async with self.lock:
            if key == "vehicle" and self.gate.owned:
                raise ValueError("stop_before_vehicle_change")
            candidate = self.prefs | {key: value}
            if candidate["reserve"] > candidate["house_target"] - 5:
                raise ValueError("reserve_below_target_required")
            previous = self.prefs
            self.prefs = candidate
            try:
                await self.save()
            except Exception:
                self.prefs = previous
                raise
        self.schedule()

    async def save(self):
        await self.store.async_save({"prefs": self.prefs, "journal": self.gate.journal()})

    def identify(self, *, new_session=False):
        now = datetime.now(timezone.utc).timestamp()
        detected = []
        for p in self.settings["vehicle_profiles"]:
            if not p["identity_entity"]:
                continue
            try:
                row = state(self.hass.states, p["identity_entity"])
                if 0 <= now - timestamp(row) <= 120 and row.state == p["identity_value"]:
                    detected.append(p["id"])
            except ValueError:
                pass
        return resolve(
            self.settings["vehicle_profiles"],
            self.prefs["vehicle"],
            detected,
            locked=None if new_session else self.vehicle_lock,
        )

    def snapshot(self):
        now = datetime.now(timezone.utc).timestamp()
        cfg = replace(
            config(self.settings),
            max_current_a=int(self.prefs["current"]),
            target_soc_pct=self.prefs["house_target"],
            reserve_pct=self.prefs["reserve"] if self.settings["battery_soc_entity"] else None,
        )
        self.policy = cfg
        s, issues, _ = build_snapshot(self.hass.states, self.settings, cfg, now)
        vehicle = None
        selected = self.vehicle_lock
        if selected is None:
            try:
                selected = self.identify()
            except ValueError as exc:
                issues += (str(exc),)
        profile = next(
            (p for p in self.settings["vehicle_profiles"] if selected and p["id"] == selected.profile_id), None
        )
        vehicle_entity = profile["soc_entity"] if profile else ""
        if vehicle_entity:
            try:
                vehicle = scalar(self.hass.states, vehicle_entity, now, 900, 0, 100, "%")
            except ValueError:
                issues += ("vehicle_soc_invalid",)
        mode = Mode.PV if self.prefs["mode"] == "AUTO" else Mode.MANUAL_SOC if vehicle_entity else Mode.MANUAL_DIRECT
        return replace(
            s,
            mode=mode,
            manual_current_a=int(self.prefs["current"]),
            owner="carcharge" if self.gate.owned else "none",
            reconciled=True,
            vehicle_soc=vehicle,
            vehicle_soc_configured=bool(vehicle_entity),
            vehicle_target_soc=self.prefs["vehicle_target"],
        ), issues

    async def command(self, name):
        async with self.lock:
            if name == "start":
                check_outputs(self.hass, self.settings, self.entry.entry_id)
                if self.gate.owned:
                    raise ValueError("stop_before_vehicle_change")
                self.vehicle_lock = self.identify(new_session=True)
                s, _ = self.snapshot()
                if s.vehicle_soc_configured and not s.vehicle_soc:
                    raise ValueError("vehicle_soc_invalid")
                self.gate.start(s, self.policy)
                self.memory = Memory()
                self.fault = None
            elif name == "stop":
                self.gate.stop()
            else:
                raise ValueError("invalid_command")
            try:
                await self.save()
            except Exception:
                self.gate.fail("storage_failure")
                raise
        self.schedule()

    @callback
    def _changed(self, event):
        self.schedule()

    @callback
    def schedule(self, *_):
        if self.closed:
            return
        self.dirty = True
        if self.task is None or self.task.done():
            self.task = self.hass.async_create_task(self._run())

    def target_phase(self, s):
        c, now = s.charger, s.now
        if self.prefs["phase"] != "AUTO":
            self.candidate = self.candidate_since = None
            return int(self.prefs["phase"][0]), None
        if self.phase_target is not None and c.phases != self.phase_target:
            return self.phase_target, None
        self.phase_target = None
        if self.gate.last_switch is not None and now - self.gate.last_switch < 360:
            self.candidate = self.candidate_since = None
            return c.phases, self.gate.last_switch + 360
        soc = (
            s.battery_soc.value
            if s.battery_soc and s.battery_soc.valid(now, self.policy.power_max_age_s, 0, 100)
            else None
        )
        slow = self.memory.surplus_slow_w
        if self.prefs["mode"] == "MAN":
            # Without a PV policy decision MAN/AUTO phases retains confirmed phase.
            return c.phases, None
        if soc is None or slow is None or self.memory.power_missing_since is not None:
            self.candidate = self.candidate_since = None
            return c.phases, None
        goal = self.memory.effective_target_pct or self.prefs["house_target"]
        capable = min(self.settings["pv_peak_w"], self.policy.inverter_ac_limit_w) >= 4840
        wanted = (
            3
            if c.phases == 1 and capable and slow >= 4840 and soc >= goal + 5
            else 1
            if c.phases == 3 and (not capable or slow < 4340 or soc < goal + 3)
            else c.phases
        )
        if wanted == c.phases:
            self.candidate = self.candidate_since = None
            return wanted, None
        if self.candidate != wanted:
            self.candidate, self.candidate_since = wanted, now
        due = self.candidate_since + (180 if wanted == 3 else 120)
        if now >= due:
            self.phase_target = wanted
            return wanted, None
        return c.phases, due

    async def _run(self):
        try:
            while self.dirty and not self.closed:
                self.dirty = False
                async with self.lock:
                    await self._tick()
        except Exception as exc:
            self.fault = type(exc).__name__
            self.gate.fail("adapter_failure")
            LOG.exception("SCC control stopped after adapter failure")
            self._publish(None, ("adapter_failure",))

    async def _tick(self):
        if self.cancel:
            self.cancel()
            self.cancel = None
        identity_issue = None
        if self.gate.armed and self.vehicle_lock:
            try:
                self.identify()
            except ValueError as exc:
                identity_issue = str(exc)
                self.gate.fail(identity_issue)
        s, issues = self.snapshot()
        if identity_issue:
            issues += (identity_issue,)
        if self.gate.armed and s.vehicle_soc_configured and s.vehicle_soc is None:
            # Missing car SOC must not turn a bounded MAN session into unlimited charging.
            self.gate.fail("vehicle_soc_invalid")
        d, self.memory = evaluate(self.policy, s, self.memory)
        allow = self.gate.armed and d.action in (Action.START, Action.SET_CURRENT, Action.NOOP)
        if d.action in (Action.NOOP, Action.WAIT):
            allow = s.charger.allowed is True
        # Power-data hold preserves the confirmed state, never invents start/current.
        if self.memory.power_missing_since is not None:
            allow = s.charger.allowed is True
        current = int(d.current_a or s.charger.current_a or 6)
        phases, phase_due = self.target_phase(s)
        if s.vehicle_soc_configured and self.prefs["mode"] == "AUTO":
            if not s.vehicle_soc:
                allow = s.charger.allowed is True
                current = s.charger.current_a
            elif s.vehicle_soc.value >= self.prefs["vehicle_target"]:
                self.gate.stop()
                allow = False
        if d.reason == "vehicle_soc_target_reached":
            self.gate.stop()
            allow = False
        # During a requested phase change keep the charge intent; gate performs stop/zero/ACK.
        if phases != s.charger.phases and self.gate.armed and d.action not in (Action.STOP, Action.BLOCK):
            allow = True
        before = self.gate.journal()
        output = self.gate.step(s, self.policy, allow=allow, current=current, phases=phases)
        if not self.gate.owned:
            self.vehicle_lock = None
        if output or before != self.gate.journal():
            await self.save()
        if output:
            domain, service, data = output_call(self.settings, output)
            row = self.hass.states.get(data["entity_id"])
            if row is None or row.state in ("unavailable", "unknown"):
                self.gate.fail("output_unavailable")
            else:
                try:
                    await asyncio.wait_for(self.hass.services.async_call(domain, service, data, blocking=True), 5)
                except Exception:
                    self.gate.fail("output_service_failed")
            # Service return is NOT acknowledgement; only a new feedback report is.
        self.last_snapshot = s
        self._publish(d, issues)
        if self.gate.owned:
            due = [x for x in (self.gate.next_at, phase_due, next_deadline(s, self.policy, d)) if x and x > s.now]
            if due:
                self.cancel = async_call_later(self.hass, max(0.05, min(due) - s.now), self.schedule)

    def _publish(self, d, issues):
        s = getattr(self, "last_snapshot", None)

        def value(reading, maximum=1000000):
            return (
                reading.value
                if reading and s and reading.valid(s.now, self.policy.power_max_age_s, -maximum, maximum)
                else None
            )

        ev = value(s.ev_power_w) if s else None
        pv = value(s.pv_power_w) if s else None
        discharge = value(s.battery_discharge_w) if s else None
        export = value(s.grid_export_w) if s else None
        if pv is not None and self.policy.pv_power_is_dc:
            pv *= self.policy.pv_conversion_efficiency
        if discharge is not None and self.policy.battery_power_is_dc:
            discharge = (
                discharge * self.policy.battery_conversion_efficiency
                if discharge >= 0
                else discharge / self.policy.battery_conversion_efficiency
            )
        # Grid positive export and battery positive discharge internally; UI positive import/charge.
        house = (
            pv + (discharge or 0) - export - ev
            if all(x is not None for x in (pv, export, ev)) and (not s.has_battery or discharge is not None)
            else None
        )
        feedback_ok = bool(s and s.charger.valid(s.now, self.policy))
        m = self.memory
        pv_command = (
            "HOLD"
            if m.power_missing_since is not None
            else "ON"
            if m.full_battery_active
            else ("ON" if m.surplus_slow_w >= m.pv_on_w else "OFF" if m.surplus_slow_w < m.pv_off_w else "HOLD")
            if all(x is not None for x in (m.surplus_slow_w, m.pv_on_w, m.pv_off_w))
            else "OFF"
        )
        data = {
            "observation_only": False,
            "action": self.gate.status,
            "reason": self.gate.error or (d.reason if d else self.fault),
            "proposed_current": d.current_a if d else None,
            "actual_current": self.last_snapshot.charger.current_a if hasattr(self, "last_snapshot") else None,
            "available_power": d.available_w if d else None,
            "comparison": "active_control",
            "vehicles": [
                {
                    "id": p["id"],
                    "name": p["name"],
                    "has_soc": bool(p["soc_entity"]),
                    "automatic": bool(p["identity_entity"]),
                }
                for p in self.settings["vehicle_profiles"]
            ],
            "vehicle_soc": self.last_snapshot.vehicle_soc.value
            if hasattr(self, "last_snapshot") and self.last_snapshot.vehicle_soc
            else None,
            "vehicle_soc_configured": self.last_snapshot.vehicle_soc_configured
            if hasattr(self, "last_snapshot")
            else False,
            "issues": list(issues),
            "prefs": dict(self.prefs),
            "vehicle_id": self.vehicle_lock.profile_id if self.vehicle_lock else None,
            "armed": self.gate.armed,
            "owned": self.gate.owned,
        }
        data.update(
            {
                "telemetry": {
                    "power": ev,
                    "pv": pv,
                    "house": house,
                    "grid": -export if export is not None else None,
                    "batteryPower": -discharge if discharge is not None else None,
                    "batterySoc": value(s.battery_soc, 100) if s else None,
                    "connected": s.charger.connected if feedback_ok else None,
                    "allowed": s.charger.allowed if feedback_ok else None,
                    "phases": s.charger.phases if feedback_ok else None,
                    "current": s.charger.current_a if feedback_ok else None,
                    "feedbackValid": feedback_ok,
                    "energy": None,
                },
                "has_battery": bool(s and s.has_battery),
                "external_target": bool(s and s.target_source_configured),
                "target_input_pct": s.battery_target_soc.value
                if s and s.battery_target_soc
                else self.prefs["house_target"]
                if s and not s.target_source_configured
                else None,
                "pv_command": pv_command,
                "data_held": m.power_missing_since is not None,
                "full_battery_active": m.full_battery_active,
                "reserve_blocked": m.reserve_blocked,
                "current_target_pending": m.current_target_a,
                "next_check_at": d.next_check_at if d else None,
                **{
                    key: getattr(m, key)
                    for key in (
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
            }
        )
        # Show the current configured curve target even in MAN, where the PV
        # decision path does not update its memory. No change to policy decisions.
        if s and s.has_battery and data["target_input_pct"] is not None and self.policy.target_enabled:
            data["display_target_pct"] = curve(
                value(s.battery_soc, 100) or 50,
                data["target_input_pct"],
                self.policy.target_offset_pct,
                self.policy.battery_min_soc_pct,
                self.policy.battery_max_soc_pct,
                self.policy.curve_scale,
                self.policy.battery_charge_limit_w,
            )["target_effective_pct"]
        else:
            data["display_target_pct"] = None
        if data != self.data:
            self.async_set_updated_data(data)

    async def shutdown(self):
        # Preserve ownership for stop reconciliation after reload; never auto-resume.
        self.gate.stop()
        await self.save()
        self.closed = True
        if self.cancel:
            self.cancel()
        if self.unsubscribe:
            self.unsubscribe()
        if self.task and not self.task.done():
            await self.task
        leases = self.hass.data.get(DOMAIN + "_leases", {})
        for key in list(leases):
            if leases[key] == self.entry.entry_id:
                del leases[key]

    def diagnostics(self):
        return {
            "observation_only": False,
            "status": self.data,
            "preferences": self.prefs,
            "journal": self.gate.journal(),
        }
