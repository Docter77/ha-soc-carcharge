"""SCC observation by default; explicitly configured active entity adapter."""

from pathlib import Path

from homeassistant.components.http import StaticPathConfig
from homeassistant.const import Platform
from homeassistant.helpers import config_validation as cv
from .runtime import Runtime
from .settings import DOMAIN, VERSION, validate, live_options_only

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

PLATFORMS = [Platform.SENSOR, Platform.BUTTON, Platform.NUMBER, Platform.SELECT, Platform.SWITCH, Platform.TIME, Platform.DATETIME]


async def async_setup(hass, config):
    """Serve bundled code only, once per HA lifetime; never expose config files."""
    await hass.http.async_register_static_paths([
        StaticPathConfig(
            "/carcharge_observer_static",
            str(Path(__file__).parent / "frontend"),
            True,
        ),
        StaticPathConfig('/scc_static_' + VERSION.replace('.', '_'), str(Path(__file__).parent / 'frontend'), True),
    ])
    return True


async def async_setup_entry(hass, entry):
    settings = validate(dict(entry.data) | dict(entry.options))
    if settings["control_enabled"]:
        from .active import ActiveRuntime
        runtime = ActiveRuntime(hass, entry, settings)
    else:
        runtime = Runtime(hass, entry, settings)
    entry.runtime_data = runtime
    try:
        if settings["control_enabled"]:
            await runtime.initialize()
        else:
            await runtime.initialize()
        await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    except Exception:
        if settings["control_enabled"]:
            await runtime.shutdown()
        else:
            runtime.stop()
        raise
    entry.async_on_unload(entry.add_update_listener(_reload))
    return True


async def _reload(hass, entry):
    runtime=entry.runtime_data
    updated=validate(dict(entry.data)|dict(entry.options))
    if runtime.settings['control_enabled'] and updated==runtime.settings:
        return
    if runtime.settings['control_enabled'] and live_options_only(runtime.settings,updated):
        await runtime.update_live_options(updated)
        return
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass, entry):
    runtime = entry.runtime_data
    if runtime.settings["control_enabled"] and runtime.gate.owned:
        # Never strand an owned charging session by unloading its controller.
        # User must stop and receive confirmation first. HA restart retains journal.
        return False
    if await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        if entry.runtime_data.settings["control_enabled"]:
            await entry.runtime_data.shutdown()
        else:
            entry.runtime_data.stop()
        return True
    return False
