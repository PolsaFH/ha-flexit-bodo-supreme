"""Numbers: setpoints and timers."""
from __future__ import annotations

from dataclasses import dataclass

from homeassistant.components.number import NumberEntity, NumberEntityDescription, NumberMode
from homeassistant.const import PERCENTAGE, EntityCategory, UnitOfTemperature, UnitOfTime
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import FlexitConfigEntry
from . import protocol
from .const import MAX_QUIET_MINUTES, MIN_QUIET_MINUTES
from .entity import FlexitEntity
from .protocol import P

# Reads come from the coordinator; writes go one at a time.
PARALLEL_UPDATES = 1


@dataclass(frozen=True, kw_only=True)
class FlexitNumberDescription(NumberEntityDescription):
    param: int


NUMBERS: tuple[FlexitNumberDescription, ...] = (
    FlexitNumberDescription(
        key="humidity_setpoint", param=P.HUMIDITY_SETPOINT, icon="mdi:water-percent",
        native_min_value=40, native_max_value=80, native_step=1,
        native_unit_of_measurement=PERCENTAGE, mode=NumberMode.SLIDER,
    ),
    FlexitNumberDescription(
        key="afterrun_minutes", param=P.AFTERRUN_MINUTES, icon="mdi:timer-cog-outline",
        native_min_value=0, native_max_value=60, native_step=1,
        native_unit_of_measurement=UnitOfTime.MINUTES, entity_category=EntityCategory.CONFIG,
    ),
    FlexitNumberDescription(
        key="air_quality_setpoint", param=P.AIR_QUALITY_SETPOINT, icon="mdi:air-filter",
        native_min_value=50, native_max_value=500, native_step=10,
        entity_category=EntityCategory.CONFIG,
    ),
    FlexitNumberDescription(
        key="temperature_setpoint", param=P.TEMPERATURE_SETPOINT, icon="mdi:thermometer",
        native_min_value=18, native_max_value=36, native_step=1,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS, entity_category=EntityCategory.CONFIG,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant, entry: FlexitConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    coordinator = entry.runtime_data
    entities: list[NumberEntity] = [
        FlexitNumber(coordinator, d) for d in NUMBERS if coordinator.has(d.param)
    ]
    if coordinator.has(P.HUMIDITY_CONTROL):
        entities.append(FlexitQuietMinutes(coordinator, "quiet_minutes"))
    async_add_entities(entities)


class FlexitNumber(FlexitEntity, NumberEntity):
    entity_description: FlexitNumberDescription

    def __init__(self, coordinator, description: FlexitNumberDescription) -> None:
        super().__init__(coordinator, description.key)
        self.entity_description = description
        self._param = description.param

    @property
    def native_value(self) -> float | None:
        return protocol.as_uint(self.coordinator.value(self._param))

    async def async_set_native_value(self, value: float) -> None:
        await self.coordinator.async_write({self._param: int(round(value))})


class FlexitQuietMinutes(FlexitEntity, NumberEntity):
    """How long 'Stille bad' lasts. Stored in HA, not on the fan."""

    _attr_icon = "mdi:timer-sand"
    _attr_native_min_value = MIN_QUIET_MINUTES
    _attr_native_max_value = MAX_QUIET_MINUTES
    _attr_native_step = 5
    _attr_native_unit_of_measurement = UnitOfTime.MINUTES
    _attr_mode = NumberMode.BOX

    @property
    def native_value(self) -> float:
        return self.coordinator.quiet_minutes

    async def async_set_native_value(self, value: float) -> None:
        await self.coordinator.async_set_quiet_minutes(int(value))
