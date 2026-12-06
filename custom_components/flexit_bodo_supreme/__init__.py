"""Flexit Bodø Supreme bathroom fan, fully local over UDP."""
from __future__ import annotations

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST, CONF_PORT, Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv, service
from homeassistant.helpers.typing import ConfigType

from .client import FlexitClient
from .const import (
    CONF_DEVICE_ID,
    CONF_PIN,
    DEFAULT_PORT,
    DOMAIN,
    MAX_QUIET_MINUTES,
    MIN_QUIET_MINUTES,
    SERVICE_START_QUIET_BATH,
)
from .coordinator import FlexitCoordinator

PLATFORMS: list[Platform] = [
    Platform.BINARY_SENSOR,
    Platform.NUMBER,
    Platform.SELECT,
    Platform.SENSOR,
    Platform.SWITCH,
    Platform.TIME,
]

type FlexitConfigEntry = ConfigEntry[FlexitCoordinator]

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Register actions once, independent of config entries."""
    service.async_register_platform_entity_service(
        hass,
        DOMAIN,
        SERVICE_START_QUIET_BATH,
        entity_domain=Platform.SWITCH,
        schema={
            vol.Optional("minutes"): vol.All(
                vol.Coerce(int), vol.Range(min=MIN_QUIET_MINUTES, max=MAX_QUIET_MINUTES)
            )
        },
        func="async_start_quiet_bath",
    )
    return True


async def async_setup_entry(hass: HomeAssistant, entry: FlexitConfigEntry) -> bool:
    client = FlexitClient(
        host=entry.data[CONF_HOST],
        device_id=entry.data[CONF_DEVICE_ID],
        pin=entry.data[CONF_PIN],
        port=entry.data.get(CONF_PORT, DEFAULT_PORT),
    )
    coordinator = FlexitCoordinator(hass, entry, client)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_async_options_updated))
    return True


async def _async_options_updated(hass: HomeAssistant, entry: FlexitConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: FlexitConfigEntry) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
