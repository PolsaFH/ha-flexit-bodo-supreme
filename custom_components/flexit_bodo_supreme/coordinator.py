"""Polling coordinator and the "quiet bath" logic."""
from __future__ import annotations

import logging
from datetime import datetime, timedelta
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.event import async_track_point_in_utc_time
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from . import protocol
from .client import FlexitClient, FlexitConnectionError
from .const import (
    CONF_SCAN_INTERVAL,
    DEFAULT_QUIET_MINUTES,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
)
from .protocol import P

_LOGGER = logging.getLogger(__name__)

HUMIDITY_OFF = 0
HUMIDITY_AUTO = 1

STORAGE_VERSION = 1


class FlexitCoordinator(DataUpdateCoordinator[dict[int, bytes]]):
    """Holds the latest raw parameter values, keyed by parameter number."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, client: FlexitClient) -> None:
        interval = entry.options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=f"{DOMAIN} {entry.title}",
            update_interval=timedelta(seconds=interval),
        )
        self.client = client
        self.entry = entry
        self.firmware: str | None = None

        # Quiet bath state, persisted so a restart of HA does not leave
        # humidity control switched off for good.
        self._store: Store[dict[str, Any]] = Store(
            hass, STORAGE_VERSION, f"{DOMAIN}.{client.device_id}.quiet"
        )
        self.quiet_minutes: int = DEFAULT_QUIET_MINUTES
        self.quiet_until: datetime | None = None
        self._quiet_restore_mode: int | None = None
        self._quiet_unsub: CALLBACK_TYPE | None = None

    # --- polling -------------------------------------------------------------

    async def _async_setup(self) -> None:
        try:
            info = await self.client.read(protocol.INFO_PARAMS)
        except FlexitConnectionError as err:
            raise UpdateFailed(str(err)) from err
        self.firmware = protocol.firmware_string(info.get(P.FIRMWARE))
        await self._async_load_quiet_state()

    async def _async_update_data(self) -> dict[int, bytes]:
        try:
            values = await self.client.read(protocol.STATUS_PARAMS)
        except FlexitConnectionError as err:
            raise UpdateFailed(str(err)) from err
        if not values:
            raise UpdateFailed("the fan answered without any values")
        return values

    def value(self, param: int) -> bytes | None:
        return (self.data or {}).get(param)

    def has(self, param: int) -> bool:
        return param not in self.client.skipped

    async def async_write(self, values: dict[int, int | bytes]) -> None:
        """Write to the fan, merge the echoed values and schedule a refresh."""
        try:
            echoed = await self.client.write(values)
        except FlexitConnectionError as err:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="write_failed",
                translation_placeholders={"error": str(err)},
            ) from err
        if echoed:
            self.async_set_updated_data({**(self.data or {}), **echoed})
        await self.async_request_refresh()

    # --- quiet bath ----------------------------------------------------------

    @property
    def quiet_active(self) -> bool:
        return self.quiet_until is not None

    async def async_start_quiet(self, minutes: int | None = None) -> None:
        """Pause humidity control (and stop boost) for a while, then restore it."""
        minutes = minutes or self.quiet_minutes
        current = protocol.as_uint(self.value(P.HUMIDITY_CONTROL))
        if not self.quiet_active:
            # Remember what to go back to. If it was already off, go back to auto
            # would be surprising, so keep "off".
            self._quiet_restore_mode = current if current is not None else HUMIDITY_AUTO
        writes: dict[int, int | bytes] = {P.HUMIDITY_CONTROL: HUMIDITY_OFF}
        if protocol.as_bool(self.value(P.BOOST)):
            writes[P.BOOST] = 0
        self.quiet_until = dt_util.utcnow() + timedelta(minutes=minutes)
        self._schedule_quiet_end()
        await self._async_save_quiet_state()
        await self.async_write(writes)

    async def async_stop_quiet(self) -> None:
        """End quiet bath now and restore humidity control."""
        restore = self._quiet_restore_mode
        self._cancel_quiet_timer()
        if restore is not None:
            # Write first: if the fan is unreachable this raises and the quiet
            # state (with the mode to restore) is kept for the retry.
            await self.async_write({P.HUMIDITY_CONTROL: restore})
        self.quiet_until = None
        self._quiet_restore_mode = None
        await self._async_save_quiet_state()
        self.async_update_listeners()

    def _schedule_quiet_end(self) -> None:
        self._cancel_quiet_timer()
        if self.quiet_until is None:
            return

        @callback
        def _ended(_now: datetime) -> None:
            self._quiet_unsub = None
            self.hass.async_create_task(self._async_quiet_timer_done())

        self._quiet_unsub = async_track_point_in_utc_time(self.hass, _ended, self.quiet_until)

    async def _async_quiet_timer_done(self) -> None:
        try:
            await self.async_stop_quiet()
        except HomeAssistantError as err:
            # Fan unreachable right now: try again in a minute.
            _LOGGER.warning("Could not restore humidity control, retrying: %s", err)
            self.quiet_until = dt_util.utcnow() + timedelta(minutes=1)
            self._schedule_quiet_end()

    def _cancel_quiet_timer(self) -> None:
        if self._quiet_unsub is not None:
            self._quiet_unsub()
            self._quiet_unsub = None

    async def _async_load_quiet_state(self) -> None:
        stored = await self._store.async_load() or {}
        self.quiet_minutes = int(stored.get("minutes", DEFAULT_QUIET_MINUTES))
        until = stored.get("until")
        restore = stored.get("restore")
        if until and restore is not None:
            self.quiet_until = dt_util.parse_datetime(until)
            self._quiet_restore_mode = int(restore)
            if self.quiet_until is not None and self.quiet_until <= dt_util.utcnow():
                # Ran out while HA was down: restore right away (soon after start).
                self.quiet_until = dt_util.utcnow() + timedelta(seconds=5)
            self._schedule_quiet_end()

    async def _async_save_quiet_state(self) -> None:
        await self._store.async_save(
            {
                "minutes": self.quiet_minutes,
                "until": self.quiet_until.isoformat() if self.quiet_until else None,
                "restore": self._quiet_restore_mode,
            }
        )

    async def async_set_quiet_minutes(self, minutes: int) -> None:
        self.quiet_minutes = minutes
        await self._async_save_quiet_state()
        self.async_update_listeners()

    async def async_shutdown(self) -> None:
        self._cancel_quiet_timer()
        await super().async_shutdown()
