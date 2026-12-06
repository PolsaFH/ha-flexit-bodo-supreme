"""Switches."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from homeassistant.components.switch import SwitchEntity, SwitchEntityDescription
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import FlexitConfigEntry
from . import protocol
from .entity import FlexitEntity
from .protocol import P

# Reads come from the coordinator; writes go one at a time.
PARALLEL_UPDATES = 1


@dataclass(frozen=True, kw_only=True)
class FlexitSwitchDescription(SwitchEntityDescription):
    param: int


SWITCHES: tuple[FlexitSwitchDescription, ...] = (
    FlexitSwitchDescription(key="boost", param=P.BOOST, icon="mdi:fan-plus"),
    FlexitSwitchDescription(key="mode_24h", param=P.MODE_24H, icon="mdi:clock-outline"),
    FlexitSwitchDescription(key="silent_mode", param=P.SILENT_MODE, icon="mdi:volume-off"),
    FlexitSwitchDescription(key="interval_mode", param=P.INTERVAL_MODE, icon="mdi:timer-sync-outline"),
    FlexitSwitchDescription(key="motion_sensor", param=P.MOTION_SENSOR, icon="mdi:motion-sensor", entity_category=EntityCategory.CONFIG),
    FlexitSwitchDescription(key="light_sensor", param=P.LIGHT_SENSOR, icon="mdi:brightness-6", entity_category=EntityCategory.CONFIG),
    FlexitSwitchDescription(key="cloud_allowed", param=P.CLOUD_ALLOWED, icon="mdi:cloud-off-outline", entity_category=EntityCategory.CONFIG),
)


async def async_setup_entry(
    hass: HomeAssistant, entry: FlexitConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    coordinator = entry.runtime_data
    entities: list[SwitchEntity] = [
        FlexitSwitch(coordinator, d) for d in SWITCHES if coordinator.has(d.param)
    ]
    for key, param in (("humidity_sensor", P.HUMIDITY_CONTROL), ("air_quality_sensor", P.AIR_QUALITY_CONTROL)):
        if coordinator.has(param):
            entities.append(FlexitControlSwitch(coordinator, key, param))
    if coordinator.has(P.HUMIDITY_CONTROL):
        entities.append(FlexitQuietBathSwitch(coordinator, "quiet_bath"))
    async_add_entities(entities)


class FlexitSwitch(FlexitEntity, SwitchEntity):
    entity_description: FlexitSwitchDescription

    def __init__(self, coordinator, description: FlexitSwitchDescription) -> None:
        super().__init__(coordinator, description.key)
        self.entity_description = description
        self._param = description.param

    @property
    def is_on(self) -> bool | None:
        return protocol.as_bool(self.coordinator.value(self._param))

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self.coordinator.async_write({self._param: 1})

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self.coordinator.async_write({self._param: 0})


class FlexitControlSwitch(FlexitEntity, SwitchEntity):
    """On/off view of a 3-state sensor control (off / auto / manual).

    Off writes 0. On goes back to the last mode that was on (manual or
    auto), or auto if none is known.
    """

    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, coordinator, key: str, param: int) -> None:
        super().__init__(coordinator, key)
        self._param = param
        self._last_on = 1
        self._attr_icon = "mdi:water-percent" if param == P.HUMIDITY_CONTROL else "mdi:air-filter"

    @property
    def is_on(self) -> bool | None:
        value = protocol.as_uint(self.coordinator.value(self._param))
        if value is None:
            return None
        if value in (1, 2):
            self._last_on = value
        return value != 0

    async def async_turn_on(self, **kwargs: Any) -> None:
        if self._param == P.HUMIDITY_CONTROL and self.coordinator.quiet_active:
            # Ending quiet bath puts back the mode it saved.
            await self.coordinator.async_stop_quiet()
            return
        await self.coordinator.async_write({self._param: self._last_on})

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self.coordinator.async_write({self._param: 0})


class FlexitQuietBathSwitch(FlexitEntity, SwitchEntity):
    """'Stille bad': humidity control off (and boost stopped) for N minutes, then restored."""

    _attr_icon = "mdi:shower-head"
    _param = P.HUMIDITY_CONTROL

    @property
    def is_on(self) -> bool:
        return self.coordinator.quiet_active

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        until = self.coordinator.quiet_until
        return {
            "minutes": self.coordinator.quiet_minutes,
            "until": until.isoformat() if until else None,
        }

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self.coordinator.async_start_quiet()

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self.coordinator.async_stop_quiet()

    async def async_start_quiet_bath(self, minutes: int | None = None) -> None:
        await self.coordinator.async_start_quiet(minutes)
