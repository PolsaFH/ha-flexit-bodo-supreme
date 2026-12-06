"""Sensors."""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import PERCENTAGE, REVOLUTIONS_PER_MINUTE, UnitOfTemperature, UnitOfTime
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import FlexitConfigEntry
from . import protocol
from .entity import FlexitEntity
from .protocol import P

# Read-only, all data comes from the coordinator.
PARALLEL_UPDATES = 0


@dataclass(frozen=True, kw_only=True)
class FlexitSensorDescription(SensorEntityDescription):
    param: int
    value_fn: Callable[[bytes | None], float | int | None] = protocol.as_uint


SENSORS: tuple[FlexitSensorDescription, ...] = (
    FlexitSensorDescription(
        key="temperature",
        param=P.TEMPERATURE,
        device_class=SensorDeviceClass.TEMPERATURE,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=1,
        value_fn=protocol.as_temperature,
    ),
    FlexitSensorDescription(
        key="humidity",
        param=P.HUMIDITY,
        device_class=SensorDeviceClass.HUMIDITY,
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
    ),
    FlexitSensorDescription(
        # Relative index 0-500 from the VOC sensor, not ppm.
        key="air_quality",
        param=P.AIR_QUALITY,
        icon="mdi:air-filter",
        state_class=SensorStateClass.MEASUREMENT,
    ),
    FlexitSensorDescription(
        key="speed",
        param=P.FAN_RPM,
        icon="mdi:fan",
        native_unit_of_measurement=REVOLUTIONS_PER_MINUTE,
        state_class=SensorStateClass.MEASUREMENT,
    ),
    FlexitSensorDescription(
        key="boost_remaining",
        param=P.BOOST_COUNTDOWN,
        icon="mdi:timer-outline",
        device_class=SensorDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.SECONDS,
        suggested_unit_of_measurement=UnitOfTime.MINUTES,
        value_fn=protocol.countdown_seconds,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant, entry: FlexitConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    coordinator = entry.runtime_data
    entities: list[SensorEntity] = [
        FlexitSensor(coordinator, d) for d in SENSORS if coordinator.has(d.param)
    ]
    entities.append(FlexitQuietUntilSensor(coordinator, "quiet_until"))
    async_add_entities(entities)


class FlexitSensor(FlexitEntity, SensorEntity):
    entity_description: FlexitSensorDescription

    def __init__(self, coordinator, description: FlexitSensorDescription) -> None:
        super().__init__(coordinator, description.key)
        self.entity_description = description
        self._param = description.param

    @property
    def native_value(self):
        return self.entity_description.value_fn(self.coordinator.value(self._param))


class FlexitQuietUntilSensor(FlexitEntity, SensorEntity):
    """When the quiet bath period ends (unknown when it is not running)."""

    _attr_device_class = SensorDeviceClass.TIMESTAMP
    _attr_icon = "mdi:timer-sand"

    @property
    def native_value(self) -> datetime | None:
        return self.coordinator.quiet_until
