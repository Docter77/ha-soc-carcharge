"""Opt-in car preconditioning, using the same acknowledged SCC actuator."""

from .mapping import state, timestamp


class Preheat:
    def __init__(self, runtime, saved=None):
        self.rt = runtime
        self.seen = {}
        self.qualified_seen = set()
        self.observed_once = False
        self.active = False
        self.vehicle = None
        self.created = False
        self.since = None
        saved = saved if isinstance(saved, dict) else {}
        self.blocked = set(saved.get("blocked", []))
        self.saved = saved

    def journal(self):
        return {
            "active": self.active,
            "vehicle": self.vehicle,
            "created": self.created,
            "since": self.since,
            "blocked": sorted(self.blocked),
        }

    def stop(self):
        if self.vehicle:
            self.blocked.add(self.vehicle)
        for profile in self.rt.settings["vehicle_profiles"]:
            entity = profile.get("preheat_entity")
            row = self.rt.hass.states.get(entity) if entity else None
            if row and row.state == profile.get("preheat_value", "on"):
                self.blocked.add(profile["id"])
        self.active = False
        self.created = False

    async def update(self, s, *, requested=None):
        rt = self.rt
        status = {}
        qualified = []
        rising = set()
        for p in rt.settings["vehicle_profiles"]:
            entity = p.get("preheat_entity")
            if not entity:
                continue
            value = None
            try:
                row = state(rt.hass.states, entity)
                if 0 <= s.now - timestamp(row) <= 120:
                    value = row.state == p.get("preheat_value", "on")
            except ValueError:
                pass
            previous = self.seen.get(p["id"])
            if value is not None:
                self.seen[p["id"]] = value
            if value is False:
                self.blocked.discard(p["id"])
            status[p["id"]] = value
            if value is True and previous is not True and self.observed_once:
                rising.add(p["id"])
            if value is not True or not p.get("identity_is_wallbox_specific", True):
                continue
            try:
                identity = state(rt.hass.states, p["identity_entity"])
                if identity.state == p["identity_value"] and 0 <= s.now - timestamp(identity) <= 120:
                    qualified.append(p)
                    if previous is not None and p['id'] not in self.qualified_seen:
                        rising.add(p['id'])
            except (KeyError, ValueError):
                pass
        self.qualified_seen={p['id'] for p in qualified}
        self.observed_once = True
        if not rt.prefs.get("preheat_grid", False):
            # No retroactive start when enabling while the climate signal is high.
            if self.active or any(v is True and k not in self.blocked for k, v in status.items()):
                if self.active and self.created:
                    rt.gate.stop()
                self.stop()
                await rt.save()
            return False
        if self.active:
            # Missing cloud reports do not revoke a confirmed preheat session.
            # A confirmed OFF or the existing 30-minute bound ends the override.
            if status.get(self.vehicle) is False or self.since is not None and s.now - self.since >= 1800:
                if status.get(self.vehicle) is not False:
                    self.blocked.add(self.vehicle)
                if self.created:
                    rt.gate.stop()
                self.active = False
                self.created = False
                await rt.save()
            return self.active
        if len(qualified) != 1 or qualified[0]["id"] in self.blocked:
            return False
        profile = qualified[0]
        # A loaded ON is not a new request to start a stopped wallbox after boot.
        # It can continue preheat on an already-confirmed running SCC session.
        previously_armed = rt.gate.owned and rt.gate.armed
        running = rt.gate.owned and rt.gate.armed and s.charger.allowed is True
        if requested is not None and requested != profile["id"]:
            return False
        if profile["id"] not in rising and not running and requested is None:
            return False
        guard = rt.settings["external_controller_entity"]
        if guard and (not rt.hass.states.get(guard) or rt.hass.states.get(guard).state != "off"):
            return False
        if not s.charger.valid(s.now, rt.policy) or not s.charger.connected or s.charger.error:
            return False
        try:
            # The profile itself has a fresh site-qualified plug identity.
            from .core.vehicles import Identity

            if rt.vehicle_lock and rt.vehicle_lock.profile_id != profile["id"]:
                return False
            if not rt.gate.owned:
                if s.charger.allowed is True:
                    rt.gate.adopt(s, rt.policy)
                else:
                    rt.gate.start(s, rt.policy)
            elif not rt.gate.armed:
                return False  # Never undo an explicit Stop still awaiting ACK.
        except ValueError:
            return False
        self.created = not s.charger.allowed and not previously_armed
        self.active = True
        self.vehicle = profile["id"]
        self.since = s.now
        if self.saved.get("active") and self.saved.get("vehicle") == self.vehicle and running:
            self.created = bool(self.saved.get("created"))
            self.since = self.saved.get("since") or s.now
        rt.vehicle_lock = Identity(profile["id"], False)
        await rt.save()
        return True
