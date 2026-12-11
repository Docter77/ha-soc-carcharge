"""Export only normalized replay data; omit source IDs and config-entry data."""


async def async_get_config_entry_diagnostics(hass, entry):
    return entry.runtime_data.diagnostics()
