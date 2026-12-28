"""Opt-in entity adapter. Event/deadline driven, never enabled by installation."""

import asyncio
from dataclasses import replace
from datetime import datetime, timezone
import logging
from homeassistant.core import callback
from homeassistant.exceptions import ConfigEntryNotReady
from homeassistant.helpers.event import async_call_later, async_track_state_change_event
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator
from .core.actuation import Actuator, Output
from .core.vehicles import resolve
from .mapping import state, timestamp
from .core.policy import Mode, Memory, Action, evaluate
from .core.observer import next_deadline
from .core.target import curve
from .core.metrics import PowerMetrics
from .mapping import build_snapshot, target_settings, scalar
from .settings import config, source_ids, DOMAIN
from .outputs import check_outputs, output_call
from .core.preferences import PREFS, current_limit, load_preferences, updated_preferences, validate_preference
from .telemetry import vehicle_readings, telemetry
from .battery_limit import BatteryLimit
from .preheat import Preheat

LOG = logging.getLogger(__name__)
class ActiveRuntime(DataUpdateCoordinator):
    def __init__(self, hass, entry, settings):
        super().__init__(hass, LOG, name="SCC control", config_entry=entry, update_interval=None)
        self.entry = entry
        self.settings = settings
        self.policy = config(settings)
        self.prefs = PREFS | {"house_target": settings["target_soc_pct"], "reserve": settings["reserve_pct"]}
        self.vehicle_targets = {}
        self.store = Store(hass, 1, f"{DOMAIN}.control.{entry.entry_id}")
        self.gate = Actuator()
        self.memory = Memory()
        self.lock = asyncio.Lock()
        self.task = None
        self.dirty = False
        self.closed = False
        self.cancel = self.unsubscribe = None
        self.candidate = self.candidate_since = self.phase_target = None
        self.resumed_phase = None
        self.phase_identity_until = None
        self.fault = None
        self.vehicle_lock = None
        self.battery_limit = BatteryLimit(self)
        self.sun_unsubscribers = []
        self.climate_minutes = {}
        self.preferences_loaded = False
        self.battery_waiting = False
        self.waiting_reason = None
        self.metrics = PowerMetrics()
        self.display_vehicle = None
        self.last_current_request_at = None  # RAM only; never restores a control intent.
        self.recovery_journal = None
        self.preheat = Preheat(self)
        self.pending_sun_mode = None

    async def initialize(self):
        saved = await self.store.async_load() or {}
        durations = saved.get("climate_minutes")
        if isinstance(durations, dict):
            self.climate_minutes = {k: v for k, v in durations.items() if isinstance(v, int) and 5 <= v <= 30}
        self.prefs, self.vehicle_targets = load_preferences(self.settings, saved)
        self.battery_limit = BatteryLimit(self, saved.get("battery_limit"))
        self.preheat = Preheat(self, saved.get("preheat"))
        self.pending_sun_mode = saved.get("pending_sun_mode") if saved.get("pending_sun_mode") in ("AUTO","MAN") else None
        journal = saved.get("journal") or {}
        pending = journal.get("pending") or {}
        explicit_stop = pending.get("kind") == "allow" and pending.get("value") is False
        # A restart itself never revokes permission or replays an old current/phase
        # command. Resume only this previously owned, still genuinely running
        # session; explicit Stop remains a durable intent.
        self.recovery_journal = journal if journal.get("owned") and journal.get("armed") is not False and not explicit_stop else None
        self.gate = Actuator(journal if explicit_stop else None)
        self.gate.last_switch = journal.get("last_switch")
        self.preferences_loaded = True
        for profile in self.settings["vehicle_profiles"]:
            for key in ("soc_entity", "identity_entity"):
                entity = profile[key]
                if entity and self.hass.states.get(entity) is None:
                    raise ConfigEntryNotReady(f"Waiting for vehicle source {entity}")
        for key in ("allow_output", "current_output", "phase_output", "battery_current_output"):
            entity = self.settings.get(key)
            row = self.hass.states.get(entity) if entity else None
            if entity and (row is None or row.state in ("unknown", "unavailable") or row.attributes.get("restored")):
                raise ConfigEntryNotReady(f"Waiting for output {entity}")
        check_outputs(self.hass, self.settings, self.entry.entry_id)
        leases = self.hass.data.setdefault(DOMAIN + "_leases", {})
        ids = [self.settings[k] for k in ("allow_output", "current_output", "phase_output")]
        if self.settings["battery_current_output"]:
            ids.append(self.settings["battery_current_output"])
        if any(x in leases and leases[x] != self.entry.entry_id for x in ids):
            raise ValueError("output_already_owned")
        for x in ids:
            leases[x] = self.entry.entry_id
        sources = set(source_ids(self.settings)) | set(ids)
        if self.settings["battery_current_output"]:
            sources.add(self.settings["battery_current_output"])
        for p in self.settings["vehicle_profiles"]:
            if p["soc_entity"]:
                sources.add(p["soc_entity"])
            if p["identity_entity"]:
                sources.add(p["identity_entity"])
            if p.get("preheat_entity"):
                sources.add(p["preheat_entity"])
        self.unsubscribe = async_track_state_change_event(self.hass, list(sources), self._changed)
        self._schedule_sun()
        self.schedule()

    def _schedule_sun(self):
        for cancel in self.sun_unsubscribers:
            cancel()
        self.sun_unsubscribers = []
        if self.prefs["sun_mode_switch"]:
            from homeassistant.helpers.event import async_track_sunrise, async_track_sunset
            async def sunrise():
                await self.sun_mode("AUTO")
            async def sunset():
                await self.sun_mode("MAN")
            self.sun_unsubscribers = [async_track_sunrise(self.hass, sunrise), async_track_sunset(self.hass, sunset)]

    async def update_live_options(self, settings):
        # Called only after validating that outputs, SOC and identity sources,
        # limits and all settings except PV night flags and vehicle metadata are unchanged.
        async with self.lock:
            self.settings=settings
            sources=set(source_ids(settings))
            sources.update(settings[k] for k in ('allow_output','current_output','phase_output','battery_current_output') if settings[k])
            for p in settings['vehicle_profiles']:
                sources.update(p.get(k) for k in ('soc_entity','identity_entity','preheat_entity') if p.get(k))
            if self.unsubscribe:
                self.unsubscribe()
            self.unsubscribe=async_track_state_change_event(self.hass,list(sources),self._changed)
        self.schedule()

    async def sun_mode(self, mode):
        async with self.lock:
            s,_=self.snapshot()
            running=s.charger.allowed is True and s.ev_power_w and s.ev_power_w.valid(s.now,self.policy.charger_max_age_s,50.01,1000000)
            if self.prefs['mode']=='MAN' and (self.gate.owned and self.gate.armed or running):
                self.pending_sun_mode=mode
                await self.save()
                self.schedule()
                return
        await self.preference('mode',mode)

    @property
    def manual_three_phase(self):
        return self.prefs["mode"] == "MAN" and self.prefs.get("manual_three_phase", False)

    def _validate_pref(self, key, value):
        validate_preference(self.settings, self.prefs, key, value)

    async def preference(self, key, value):
        self._validate_pref(key, value)
        async with self.lock:
            if key == "manual_three_phase" and self.gate.owned:
                # A confirmed MAN session already at its fixed 3 PH setpoint
                # can opt in without a phase change or a new start.
                current, _ = self.snapshot()
                if not (value and self.prefs["mode"] == "MAN" and self.prefs["phase"] == "3 PH"
                        and self.gate.armed and not self.gate.pending and not self.preheat.active
                        and current.charger.valid(current.now, self.policy) and not current.charger.error
                        and current.charger.connected and current.charger.allowed and current.charger.phases == 3):
                    raise ValueError("stop_before_phase_policy_change")
            if key == "phase" and self.manual_three_phase:
                if value != "3 PH":
                    raise ValueError("manual_three_phase_locked")
                return  # Do not overwrite the stored AUTO choice.
            if key == "vehicle" and self.gate.owned:
                raise ValueError("stop_before_vehicle_change")
            if key == "mode" or key == "sun_mode_switch" and not value:
                self.pending_sun_mode = None
            previous = self.prefs, self.vehicle_targets
            auto_vehicle = self.identify().profile_id if key == "vehicle_target" and self.prefs["vehicle"] == "auto" else None
            self.prefs, self.vehicle_targets = updated_preferences(
                self.settings, self.prefs, self.vehicle_targets, key, value
            )
            if auto_vehicle:
                self.vehicle_targets[auto_vehicle] = value
            try:
                await self.save()
            except Exception:
                self.prefs, self.vehicle_targets = previous
                raise
            if key == "mode" and value != previous[0]["mode"]:
                self.resumed_phase = None
                self.candidate = self.candidate_since = self.phase_target = None
        if key == "current":
            self.last_current_request_at = datetime.now(timezone.utc).timestamp()
        self.schedule()
        if key == "sun_mode_switch":
            self._schedule_sun()

    async def save(self):
        await self.store.async_save({
            "climate_minutes": self.climate_minutes,
            "prefs": self.prefs, "vehicle_targets": self.vehicle_targets, "journal": self.recovery_journal or self.gate.journal(),
            "battery_limit": self.battery_limit.lease,
            "preheat": self.preheat.journal(),
            "pending_sun_mode": self.pending_sun_mode,
        })

    def _detected(self):
        now = datetime.now(timezone.utc).timestamp()
        detected = []
        for p in self.settings["vehicle_profiles"]:
            if not p["identity_entity"] or not p.get("identity_is_wallbox_specific", True):
                continue
            try:
                row = state(self.hass.states, p["identity_entity"])
                if 0 <= now - timestamp(row) <= 120 and row.state == p["identity_value"]:
                    detected.append(p["id"])
            except ValueError:
                pass
        return detected

    def identify(self, *, new_session=False):
        return resolve(
            self.settings["vehicle_profiles"],
            self.prefs["vehicle"],
            self._detected(),
            locked=None if new_session else self.vehicle_lock,
        )

    def snapshot(self):
        now = datetime.now(timezone.utc).timestamp()
        cfg = replace(
            config(self.settings),
            max_current_a=current_limit(self.settings, self.prefs),
            current_change_delay_s=self.prefs["current_delay"],
            target_soc_pct=self.prefs["house_target"],
            reserve_pct=(self.settings["battery_min_soc_pct"] if self.prefs["mode"] == "MAN" and self.settings["battery_current_output"] else self.prefs["reserve"]) if self.settings["battery_soc_entity"] else None,
        )
        self.policy = cfg
        s, issues, _ = build_snapshot(self.hass.states, target_settings(self.settings, self.prefs), cfg, now)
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
        self.display_vehicle = profile["id"] if profile else None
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
            user_current_limit_a=int(self.prefs["current"]),
            owner="carcharge" if self.gate.owned else "none",
            reconciled=True,
            vehicle_soc=vehicle,
            vehicle_soc_configured=bool(vehicle_entity),
            vehicle_target_soc=self.vehicle_targets.get(profile["id"], self.prefs["vehicle_target"]) if profile else self.prefs["vehicle_target"],
        ), issues

    async def command(self, name):
        stop_output = None
        async with self.lock:
            if name == "start":
                guard = self.settings["external_controller_entity"]
                if guard and (not self.hass.states.get(guard) or self.hass.states.get(guard).state != "off"):
                    raise ValueError("previous_controller_enabled")
                check_outputs(self.hass, self.settings, self.entry.entry_id)
                if self.gate.owned:
                    raise ValueError("stop_before_vehicle_change")
                self.vehicle_lock = self.identify(new_session=True)
                s, _ = self.snapshot()
                if s.vehicle_soc_configured and not s.vehicle_soc:
                    raise ValueError("vehicle_soc_invalid")
                if s.charger.allowed is True:
                    self.gate.adopt(s, self.policy)
                    # Preserve the 30-s current deadline from the user's change,
                    # rather than adding another 30 s after the UI's 20-s quiet time.
                    self.memory = Memory(mode=s.mode, current_target_a=int(self.prefs["current"]),
                                         current_target_since=self.last_current_request_at)
                else:
                    self.gate.start(s, self.policy)
                    self.memory = Memory()
                # An explicit Start for the confirmed local vehicle can also
                # request supply if climate was already on when HA booted.
                if (self.prefs.get("preheat_grid") and not self.preheat.active
                        and self.vehicle_lock and self.vehicle_lock.profile_id):
                    await self.preheat.update(s, requested=self.vehicle_lock.profile_id)
                self.fault = None
            elif name == "stop":
                self.recovery_journal = None
                self.preheat.stop()
                # An explicit user Stop may stop an externally started charge.
                # Journal a stop-only claim before transport, even with missing
                # telemetry; never convert it into permission to start charging.
                self.gate.owned = True
                self.gate.stop()
                self.gate.pending = {"kind": "allow", "value": False,
                                     "issued_at": datetime.now(timezone.utc).timestamp(), "attempts": 1}
                self.gate.next_at = self.gate.pending["issued_at"] + 20
                stop_output = Output("allow", False)
            else:
                raise ValueError("invalid_command")
            try:
                await self.save()
            except Exception:
                self.gate.fail("storage_failure")
                if not stop_output:
                    raise
                LOG.exception("Explicit Stop continues despite journal storage failure")
        if stop_output:
            domain, service, data = output_call(self.settings, stop_output)
            try:
                await asyncio.wait_for(self.hass.services.async_call(domain, service, data, blocking=True), 5)
            finally:
                self.schedule()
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
        if self.manual_three_phase:
            self.candidate = self.candidate_since = self.phase_target = None
            return self.resumed_phase or 3, None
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
        if self.recovery_journal:
            s, issues = self.snapshot()
            self.last_snapshot = s
            guard = self.settings["external_controller_entity"]
            ready = s.charger.valid(s.now, self.policy) and s.ev_power_w and s.ev_power_w.valid(s.now, self.policy.charger_max_age_s, 0, 1000000)
            if not ready:
                self.gate.status = "waiting_reconcile"
                self.waiting_reason = "restart_waiting_feedback"
                self._publish(None, issues)
                return
            if s.charger.allowed is not True or s.ev_power_w.value <= 50 or not s.charger.connected:
                # The physical wallbox is stopped/waiting: never create a new
                # charge from a saved session, even if it used to be armed.
                self.recovery_journal = None
                self.waiting_reason = None
                await self.save()
            elif s.charger.error or guard and (not self.hass.states.get(guard) or self.hass.states.get(guard).state != "off"):
                self.gate.status = "waiting_reconcile"
                self.waiting_reason = "restart_waiting_exclusive_control"
                self._publish(None, issues)
                return
            else:
                try:
                    selected = self.identify(new_session=True)
                except ValueError:
                    self.gate.status = "waiting_reconcile"
                    self.waiting_reason = "restart_waiting_vehicle"
                    self._publish(None, issues)
                    return
                if s.vehicle_soc_configured and s.vehicle_soc is None:
                    self.gate.status = "waiting_reconcile"
                    self.waiting_reason = "restart_waiting_vehicle_soc"
                    self._publish(None, issues)
                    return
                self.vehicle_lock = selected
                self.gate.adopt(s, self.policy)
                # Actual confirmed current/phases are the startup baseline;
                # an unacknowledged pre-restart slider value is not replayed.
                self.prefs = self.prefs | {"current":s.charger.current_a}
                if self.manual_three_phase:
                    # An HA restart must preserve an already charging session.
                    self.resumed_phase = s.charger.phases
                elif self.prefs["phase"] != "AUTO":
                    self.prefs["phase"] = f"{s.charger.phases} PH"
                self.memory = Memory(mode=s.mode)
                self.recovery_journal = None
                self.waiting_reason = "charging_reconciled"
                await self.save()
                self._publish(None, issues)
                self.schedule()
                return
        preheat_snapshot, _ = self.snapshot()
        if not self.gate.owned and preheat_snapshot.charger.allowed is True:
            try:
                selected=self.identify(new_session=True)
                profile=next((p for p in self.settings['vehicle_profiles'] if p['id']==selected.profile_id),{})
                identity=state(self.hass.states,profile['identity_entity'])
                guard=self.settings['external_controller_entity']
                exclusive=not guard or self.hass.states.get(guard) and self.hass.states.get(guard).state=='off'
                if (profile.get('auto_takeover') is True and profile.get('identity_is_wallbox_specific',True)
                        and identity.state==profile['identity_value'] and 0<=preheat_snapshot.now-timestamp(identity)<=120
                        and exclusive and (not preheat_snapshot.vehicle_soc_configured or preheat_snapshot.vehicle_soc is not None)):
                    self.gate.adopt(preheat_snapshot,self.policy)
                    self.vehicle_lock=selected
                    if self.last_current_request_at is None:
                        self.prefs=self.prefs|{'current':preheat_snapshot.charger.current_a}
                    if not self.manual_three_phase and self.prefs['phase']!='AUTO':
                        self.prefs['phase']=f'{preheat_snapshot.charger.phases} PH'
                    self.memory=Memory(mode=preheat_snapshot.mode,current_target_a=int(self.prefs['current']),
                                       current_target_since=self.last_current_request_at)
                    await self.save()
            except (ValueError,KeyError):
                pass
        await self.preheat.update(preheat_snapshot)
        identity_issue = None
        wait_for_plug = False
        if self.gate.armed and self.vehicle_lock:
            try:
                self.identify()
                if self.phase_identity_until and not self._detected():
                    raise ValueError("vehicle_identity_missing")
            except ValueError as exc:
                identity_issue = str(exc)
                # A simulated unplug during a phase switch can briefly clear the
                # coupler. Do not authorize power until the same car is back.
                wait_for_plug = bool(
                    identity_issue == "vehicle_identity_missing" and self.phase_identity_until
                    and preheat_snapshot.now < self.phase_identity_until
                    and preheat_snapshot.charger.connected is True
                    and preheat_snapshot.charger.allowed is False
                )
                if not wait_for_plug:
                    self.gate.fail(identity_issue)
            if self.phase_identity_until and not wait_for_plug and preheat_snapshot.now >= self.phase_identity_until:
                self.phase_identity_until = None
        s, issues = self.snapshot()
        guard = self.settings["external_controller_entity"]
        if self.gate.owned and guard and (not self.hass.states.get(guard) or self.hass.states.get(guard).state != "off"):
            self.gate.fail("previous_controller_enabled")
        battery_ready = await self.battery_limit.update(s)
        if self.battery_limit.error and self.gate.owned:
            self.gate.fail(self.battery_limit.error)
        if identity_issue:
            issues += (identity_issue,)
        if self.gate.armed and not self.preheat.active and s.vehicle_soc_configured and s.vehicle_soc is None:
            # Missing car SOC must not turn a bounded MAN session into unlimited charging.
            self.gate.fail("vehicle_soc_invalid")
        control_snapshot = replace(s, mode=Mode.MANUAL_DIRECT, manual_current_a=self.policy.min_current_a,
                                   user_current_limit_a=self.policy.min_current_a,
                                   vehicle_soc_configured=False, vehicle_soc=None) if self.preheat.active else s
        # The house reserve limits storage discharge during MAN / grid HVAC.
        # The actuator below holds all starts and increases until cap feedback.
        # Keep the original policy, AUTO reserve and vehicle target untouched.
        policy = self.policy
        grid_session = (self.gate.owned and self.gate.armed and (
            self.prefs["mode"] == "MAN" or self.preheat.active and self.prefs.get("preheat_grid")
        ))
        if (grid_session and self.settings.get("battery_current_output") and not self.battery_limit.error
                and s.battery_soc and s.battery_soc.valid(s.now, policy.power_max_age_s, 0, 100)):
            policy = replace(policy, reserve_pct=None)
        d, self.memory = evaluate(policy, control_snapshot, self.memory)
        allow = self.gate.armed and d.action in (Action.START, Action.SET_CURRENT, Action.NOOP)
        if d.action in (Action.NOOP, Action.WAIT):
            allow = s.charger.allowed is True
        # Power-data hold preserves the confirmed state, never invents start/current.
        if self.memory.power_missing_since is not None:
            allow = s.charger.allowed is True
        current = int(d.current_a or s.charger.current_a or 6)
        phases, phase_due = (s.charger.phases, None) if self.preheat.active else self.target_phase(s)
        if not self.preheat.active and s.vehicle_soc_configured and self.prefs["mode"] == "AUTO":
            if not s.vehicle_soc:
                allow = s.charger.allowed is True
                current = s.charger.current_a
            elif s.vehicle_soc.value >= s.vehicle_target_soc:
                self.gate.stop()
                allow = False
        if d.reason == "vehicle_soc_target_reached":
            self.gate.stop()
            allow = False
        # During a requested phase change keep the charge intent; gate performs stop/zero/ACK.
        if phases != s.charger.phases and self.gate.armed and d.action not in (Action.STOP, Action.BLOCK):
            allow = True
        before = self.gate.journal()
        # A missing storage-limit reading or its pending acknowledgement holds
        # the last confirmed wallbox state. Never turn a data gap into a stop,
        # a start, a phase change or a current increase. Explicit stop and actual
        # policy/safety stop decisions still pass through the actuator.
        measurement_hold = (self.memory.power_missing_since is not None and d.reason != "hardware_limit")
        input_hold = ((not battery_ready and not self.battery_limit.error or measurement_hold)
                      and self.gate.owned and self.gate.armed
                      and d.action not in (Action.STOP, Action.BLOCK))
        if wait_for_plug and self.gate.armed and not s.charger.error:
            output = None
            phase_due = self.phase_identity_until
            self.waiting_reason = "phase_waiting_vehicle"
            self.gate.status = "waiting_vehicle"
        elif input_hold:
            output = None
            self.battery_waiting = True
            self.waiting_reason = "battery_limit_waiting" if not battery_ready else d.reason
            self.gate.status = "waiting_battery" if not battery_ready else "waiting_measurements"
        else:
            if self.battery_waiting and self.gate.pending:
                self.gate.pending["issued_at"] = s.now
            self.battery_waiting = False
            self.waiting_reason = None
            output = self.gate.step(s, self.policy, allow=allow, current=current, phases=phases)
        if not self.gate.owned:
            self.resumed_phase = self.phase_identity_until = None
            self.vehicle_lock = None
            if self.pending_sun_mode and s.charger.allowed is False:
                self.prefs,self.vehicle_targets=updated_preferences(self.settings,self.prefs,self.vehicle_targets,'mode',self.pending_sun_mode)
                self.pending_sun_mode=None
                await self.save()
        if output or before != self.gate.journal():
            await self.save()
        if output:
            if output.kind == "phases" and self.vehicle_lock and self._detected() == [self.vehicle_lock.profile_id]:
                self.phase_identity_until = s.now + 30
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
            if self.preheat.active and self.preheat.since is not None:
                due.append(max(s.now+.05,self.preheat.since+1800))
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
        reason = self.gate.error or self.waiting_reason or (d.reason if d else self.fault)
        if (reason in ("vehicle_identity_conflict", "vehicle_identity_missing", "vehicle_identity_ambiguous")
                and not self.gate.owned and self.display_vehicle and self._detected() == [self.display_vehicle]):
            reason = "vehicle_identity_restored"
        data = {
            "observation_only": False,
            "preferences_available": True,
            "battery_control_available": bool(self.settings["battery_current_output"]),
            "battery_limit_status": self.battery_limit.error or ("waiting_for_data" if self.battery_limit.unavailable_since is not None else (self.battery_limit.lease or {}).get("pending")) or "ready",
            "action": self.gate.status,
            "reason": reason,
            "proposed_current": d.current_a if d else None,
            "actual_current": self.last_snapshot.charger.current_a if hasattr(self, "last_snapshot") else None,
            "available_power": d.available_w if d else None,
            "comparison": "active_control",
            "vehicles": vehicle_readings(self.hass, self.settings, self.vehicle_targets, s.now if s else datetime.now(timezone.utc).timestamp()),
            "vehicle_soc": self.last_snapshot.vehicle_soc.value
            if hasattr(self, "last_snapshot") and self.last_snapshot.vehicle_soc
            else None,
            "vehicle_soc_configured": self.last_snapshot.vehicle_soc_configured
            if hasattr(self, "last_snapshot")
            else False,
            "issues": list(issues),
            "prefs": dict(self.prefs) | {"phase": "3 PH" if self.manual_three_phase else self.prefs["phase"],
                                         "vehicle_target": self.vehicle_targets.get(self.display_vehicle, self.prefs["vehicle_target"])},
            "vehicle_id": self.vehicle_lock.profile_id if self.vehicle_lock else self.display_vehicle,
            "armed": self.gate.armed,
            "owned": self.gate.owned,
            "preheat_active": self.preheat.active,
            "preheat_vehicle": self.preheat.vehicle,
            "pending_sun_mode": self.pending_sun_mode,
        }
        data.update(
            {
                "telemetry": telemetry(s, self.policy, self.hass, self.settings) if s else {},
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
        if s:
            calculated = self.metrics.update(s, self.policy)
            if self.gate.owned and self.prefs["mode"] == "AUTO" and m.surplus_fast_w is not None:
                for key in ("surplus_raw_w", "surplus_fast_w", "surplus_slow_w", "pv_on_w", "pv_off_w", "effective_target_pct"):
                    calculated.pop(key, None)
            data.update(calculated)
        if data != self.data:
            self.async_set_updated_data(data)

    async def shutdown(self):
        # Persist intent without issuing Stop merely because HA is shutting down.
        # Startup only reconciles an actually running charge, never starts idle.
        if self.preferences_loaded:
            await self.save()
        self.closed = True
        for cancel in self.sun_unsubscribers:
            cancel()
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
