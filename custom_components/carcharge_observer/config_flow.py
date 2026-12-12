"""Generic SCC setup: input/output entities and vehicle profiles."""

import voluptuous as vol

from .outputs import OUTPUT_DEFAULTS, check_outputs, check_vehicles

from .core.vehicles import profiles

import uuid

from homeassistant import config_entries

from homeassistant.core import callback

from homeassistant.helpers import selector, entity_registry

from .settings import (
    DOMAIN,
    REQUIRED,
    OPTIONAL,
    DEFAULTS,
    DERIVED,
    TARGET_MODES,
    validate,
    live_options_only,
    BOOLEAN_SOURCES,
    FEEDBACK_MODES,
)


def schema(defaults):

    fields = {}

    choose = selector.EntitySelector(selector.EntitySelectorConfig(domain=["sensor", "number"]))

    for key in REQUIRED:
        marker = vol.Required(key, **({"default": defaults[key]} if defaults.get(key) else {}))

        fields[marker] = choose

    for key in OPTIONAL:
        if key == "pv_entity":
            continue  # Migrated to the multi-source selector below.
        # Suggested value is editable/clearable; a schema default would silently

        # reinsert a removed optional source and defeat switching to a fixed target.

        marker = vol.Optional(key, description={"suggested_value": defaults.get(key, "")})

        fields[marker] = (
            selector.EntitySelector(selector.EntitySelectorConfig(domain=["binary_sensor", "switch", "input_boolean"]))
            if key in BOOLEAN_SOURCES
            else selector.EntitySelector(selector.EntitySelectorConfig(domain=["sensor", "number", "input_number"]))
            if key == "battery_target_entity"
            else choose
        )

    fields[vol.Optional("pv_entities", description={"suggested_value": defaults.get("pv_entities") or ([defaults["pv_entity"]] if defaults.get("pv_entity") else [])})] = selector.EntitySelector(selector.EntitySelectorConfig(domain=["sensor", "number"], multiple=True))
    fields[vol.Optional("pv_night_zero_entities", description={"suggested_value": defaults.get("pv_night_zero_entities", [])})] = selector.EntitySelector(selector.EntitySelectorConfig(domain=["sensor", "number"], multiple=True))
    fields[vol.Optional("grid_entities", description={"suggested_value": defaults.get("grid_entities", [])})] = selector.EntitySelector(selector.EntitySelectorConfig(domain=["sensor", "number"], multiple=True))
    for key, default in DEFAULTS.items():
        if key in DERIVED:
            continue
        if key == "grid_mode":
            fields[vol.Required(key, default=defaults.get(key, "signed"))] = selector.SelectSelector(selector.SelectSelectorConfig(options=["signed", "separate"], translation_key="grid_mode"))
            continue

        if key == "feedback_mode":
            fields[vol.Required(key, default=defaults.get(key, "goe"))] = selector.SelectSelector(
                selector.SelectSelectorConfig(options=list(FEEDBACK_MODES), translation_key="feedback_mode")
            )

            continue

        if key == "target_mode":
            mode = defaults.get(key, "legacy")

            if mode == "legacy":
                mode = "curve" if defaults.get("target_enabled", not defaults) else "surplus"

            fields[vol.Required(key, default=mode)] = selector.SelectSelector(
                selector.SelectSelectorConfig(options=list(TARGET_MODES), translation_key="target_mode")
            )

            continue

        marker = vol.Required(key, default=defaults.get(key, default))

        fields[marker] = (
            bool if type(default) is bool else (vol.Coerce(int) if type(default) is int else vol.Coerce(float))
        )

    for key, default in OUTPUT_DEFAULTS.items():
        if key == "vehicle_profiles":
            continue  # Dedicated, named vehicle form; never a JSON text field.

        domains = {"allow_output": ["switch", "select"], "current_output": ["number"], "phase_output": ["select"], "battery_current_output": ["number"]}.get(
            key
        )

        marker = (
            vol.Optional(key, description={"suggested_value": defaults.get(key, default)})
            if domains
            else vol.Optional(key, default=defaults.get(key, default))
        )

        fields[marker] = (
            selector.EntitySelector(selector.EntitySelectorConfig(domain=domains))
            if domains
            else bool
            if type(default) is bool
            else vol.Coerce(float)
            if type(default) is float
            else str
        )

    fields[vol.Optional("configure_vehicles", default=False)] = bool

    return vol.Schema(fields)


def check_sources(hass, data):

    registry = entity_registry.async_get(hass)

    for key, entity_id in [(key, data[key]) for key in REQUIRED + OPTIONAL] + [("pv_entity", x) for x in data["pv_entities"]] + [("grid_entity", x) for x in data["grid_entities"]]:

        if not entity_id:
            continue

        row = registry.async_get(entity_id)

        if row and row.platform == DOMAIN:
            raise ValueError("self_reference")

        if hass.states.get(entity_id) is None:
            raise ValueError("source_missing")

        value = hass.states.get(entity_id)

        units = {
            "current_entity": ("A",),
            "voltage_entity": ("V",),
            "grid_entity": ("W", "kW"),
            "grid_import_entity": ("W", "kW"),
            "grid_export_entity": ("W", "kW"),
            "house_entity": ("W", "kW"),
            "battery_power_entity": ("W", "kW"),
            "pv_entity": ("W", "kW"),
            "discharge_limit_entity": ("W", "kW"),
            "battery_soc_entity": ("%",),
            "battery_target_entity": ("%",),
            "cable_entity": ("A",),
            "hardware_entity": ("A",),
            "existing_target_entity": ("A",),
        }

        if key == "feedback_entity" and data["feedback_mode"] == "entities":
            units[key] = ("W", "kW")

        if key in BOOLEAN_SOURCES and value.state not in ("on", "off", "unknown", "unavailable"):
            raise ValueError("source_unit_invalid")

        if key in units and value.state not in ("unknown", "unavailable"):
            if value.attributes.get("unit_of_measurement") not in units[key]:
                raise ValueError("source_unit_invalid")


class VehicleSetup:
    """Shared vehicle editor for initial setup and options; save only at Finish."""

    def _finish(self):

        runtime = getattr(getattr(self, "config_entry", None), "runtime_data", None)

        if runtime and getattr(runtime, "gate", None) and runtime.gate.owned and not live_options_only(runtime.settings,self.pending):
            return self.async_abort(reason="stop_before_setup")

        return self.async_create_entry(
            title="SCC" if isinstance(self, config_entries.ConfigFlow) else "", data=self.pending
        )

    async def async_step_vehicles(self, user_input=None):

        errors = {}

        if user_input is not None:
            action = user_input.get("action", "")

            if action == "finish":
                try:
                    self.pending = validate(self.pending)

                    check_vehicles(self.hass, self.pending)

                    return self._finish()

                except ValueError as exc:
                    errors["base"] = str(exc)

            elif action == "add" and len(self.pending["vehicle_profiles"]) < 12:
                self.edit_id = None

                return await self.async_step_vehicle()

            elif action.startswith("edit:") or action.startswith("remove:"):
                ident = action.split(":", 1)[1]

                if any(p["id"] == ident for p in self.pending["vehicle_profiles"]):
                    self.edit_id = ident

                    return await (
                        self.async_step_vehicle() if action.startswith("edit:") else self.async_step_remove_vehicle()
                    )

        options = [{"value": "finish", "label": "Fertig / Save"}]

        if len(self.pending["vehicle_profiles"]) < 12:
            options.append({"value": "add", "label": "Fahrzeug hinzufügen / Add vehicle"})

        for p in self.pending["vehicle_profiles"]:
            options += [
                {"value": "edit:" + p["id"], "label": p["name"] + " · Bearbeiten / Edit"},
                {"value": "remove:" + p["id"], "label": p["name"] + " · Entfernen / Remove"},
            ]

        return self.async_show_form(
            step_id="vehicles",
            data_schema=vol.Schema(
                {vol.Required("action"): selector.SelectSelector(selector.SelectSelectorConfig(options=options))}
            ),
            errors=errors,
        )

    async def async_step_vehicle(self, user_input=None):

        current = next((p for p in self.pending["vehicle_profiles"] if p["id"] == self.edit_id), {})

        errors = {}

        if user_input is not None:
            candidate = {
                "id": self.edit_id or "car_" + uuid.uuid4().hex[:12],
                "name": user_input.get("name", "").strip(),
                "soc_entity": user_input.get("soc_entity", ""),
                "identity_entity": user_input.get("identity_entity", ""),
                "identity_value": user_input.get("identity_value", "on"),
                "identity_is_wallbox_specific": user_input.get("identity_is_wallbox_specific", False),
                **({"preheat_button": user_input["preheat_button"]} if user_input.get("preheat_button") else {}),
                "preheat_entity": user_input.get("preheat_entity", ""),
                "preheat_value": user_input.get("preheat_value", "on"),
                "auto_takeover": user_input.get("auto_takeover", False),
            }

            try:
                updated = [candidate if p["id"] == self.edit_id else p for p in self.pending["vehicle_profiles"]]

                if self.edit_id is None:
                    updated.append(candidate)

                updated = profiles(updated)

                check_vehicles(self.hass, {"vehicle_profiles": updated})

                self.pending["vehicle_profiles"] = updated

                return await self.async_step_vehicles()

            except ValueError as exc:
                errors["base"] = str(exc)

            current = candidate

        fields = {vol.Required("name", default=current.get("name", "")): str}

        for key, domains in (
            ("soc_entity", ["sensor", "number"]),
            ("identity_entity", ["sensor", "binary_sensor", "switch", "input_boolean"]),
            ("preheat_button", ["button"]),
            ("preheat_entity", ["sensor", "binary_sensor", "switch", "input_boolean"]),
        ):
            fields[vol.Optional(key, description={"suggested_value": current.get(key, "")})] = selector.EntitySelector(
                selector.EntitySelectorConfig(domain=domains)
            )

        fields[vol.Required("identity_value", default=current.get("identity_value", "on"))] = str
        fields[vol.Optional("preheat_value", default=current.get("preheat_value", "on"))] = str
        fields[vol.Required("identity_is_wallbox_specific", default=current.get("identity_is_wallbox_specific", False))] = bool
        fields[vol.Optional("auto_takeover", default=current.get("auto_takeover", False))] = bool

        return self.async_show_form(step_id="vehicle", data_schema=vol.Schema(fields), errors=errors)

    async def async_step_remove_vehicle(self, user_input=None):

        if user_input is not None:
            if user_input.get("confirm") is True:
                self.pending["vehicle_profiles"] = [
                    p for p in self.pending["vehicle_profiles"] if p["id"] != self.edit_id
                ]

            return await self.async_step_vehicles()

        return self.async_show_form(
            step_id="remove_vehicle", data_schema=vol.Schema({vol.Required("confirm", default=False): bool})
        )


class ObserverFlow(VehicleSetup, config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_user(self, user_input=None):

        errors = {}

        if user_input is not None:
            try:
                data = validate(user_input)

                check_sources(self.hass, data)

                check_outputs(self.hass, data, getattr(getattr(self, "config_entry", None), "entry_id", None))

                await self.async_set_unique_id(data["feedback_entity"])

                self._abort_if_unique_id_configured()

                self.pending = data

                if user_input.get("configure_vehicles"):
                    return await self.async_step_vehicles()

                return self._finish()

            except (ValueError, KeyError, TypeError, OverflowError) as exc:
                errors["base"] = (
                    str(exc)
                    if str(exc)
                    in (
                        "self_reference",
                        "control_confirmation_required",
                        "duplicate_output",
                        "output_already_owned",
                        "output_options_invalid",
                        "output_current_invalid",
                        "invalid_output",
                        "generic_sources_required",
                        "source_missing",
                        "battery_pair_required",
                        "pv_source_required",
                        "target_source_required",
                        "source_unit_invalid", "invalid_pv_sources", "invalid_grid_mode", "grid_source_required", "grid_pair_required",
                    )
                    else "invalid_settings"
                )

        return self.async_show_form(step_id="user", data_schema=schema(user_input or {}), errors=errors)

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):

        return ObserverOptions()


class ObserverOptions(VehicleSetup, config_entries.OptionsFlow):
    async def async_step_init(self, user_input=None):

        defaults = dict(self.config_entry.data) | dict(self.config_entry.options)

        errors = {}

        if user_input is not None:
            try:
                runtime = getattr(self.config_entry, "runtime_data", None)

                data = validate({"vehicle_profiles": defaults.get("vehicle_profiles", [])} | user_input)
                if runtime and getattr(runtime,"gate",None) and runtime.gate.owned and not live_options_only(runtime.settings,data):
                    raise ValueError("stop_before_setup")

                check_sources(self.hass, data)

                check_outputs(self.hass, data, getattr(getattr(self, "config_entry", None), "entry_id", None))

                if data["feedback_entity"] != self.config_entry.unique_id:
                    raise ValueError("identity_changed")

                self.pending = data

                if user_input.get("configure_vehicles"):
                    return await self.async_step_vehicles()

                return self._finish()

            except (ValueError, KeyError, TypeError, OverflowError) as exc:
                errors["base"] = (
                    str(exc)
                    if str(exc)
                    in (
                        "stop_before_setup",
                        "self_reference",
                        "control_confirmation_required",
                        "duplicate_output",
                        "output_already_owned",
                        "output_options_invalid",
                        "output_current_invalid",
                        "invalid_output",
                        "generic_sources_required",
                        "source_missing",
                        "battery_pair_required",
                        "pv_source_required",
                        "target_source_required",
                        "identity_changed",
                        "source_unit_invalid", "invalid_pv_sources", "invalid_grid_mode", "grid_source_required", "grid_pair_required",
                    )
                    else "invalid_settings"
                )

            defaults.update(user_input)

        return self.async_show_form(step_id="init", data_schema=schema(defaults), errors=errors)
