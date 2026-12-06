"""Binary sensors: what is driving the fan right now."""
from __future__ import annotations

from dataclasses import dataclass

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
    BinarySensorEntityDescription,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import FlexitConfigEntry
from . import protocol
from .entity import FlexitEntity
from .protocol import P

# Read-only, all data comes from the coordinator.
PARALLEL_UPDATES = 0


@dataclass(frozen=True, kw_only=True)
class FlexitBinaryDescription(BinarySensorEntityDescription):
    param: int


BINARY_SENSORS: tuple[FlexitBinaryDescription, ...] = (
    FlexitBinaryDescription(key="humidity_high", param=P.HUMIDITY_HIGH, device_class=BinarySensorDeviceClass.MOISTURE),
    FlexitBinaryDescription(key="air_quality_bad", param=P.AIR_QUALITY_BAD, device_class=BinarySensorDeviceClass.PROBLEM),
    FlexitBinaryDescription(key="temperature_high", param=P.TEMPERATURE_HIGH, device_class=BinarySensorDeviceClass.HEAT),
    FlexitBinaryDescription(key="motion", param=P.MOTION_TRIGGERED, device_class=BinarySensorDeviceClass.MOTION),
    FlexitBinaryDescription(key="light", param=P.LIGHT_TRIGGERED, device_class=BinarySensorDeviceClass.LIGHT),
    FlexitBinaryDescription(key="afterrun_running", param=P.AFTERRUN_ACTIVE, device_class=BinarySensorDeviceClass.RUNNING),
    FlexitBinaryDescription(key="interval_running", param=P.INTERVAL_RUNNING, device_class=BinarySensorDeviceClass.RUNNING),
    FlexitBinaryDescription(key="silent_running", param=P.SILENT_RUNNING, device_class=BinarySensorDeviceClass.RUNNING),
)


async def async_setup_entry(
    hass: HomeAssistant, entry: FlexitConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    coordinator = entry.runtime_data
    async_add_entities(
        FlexitBinarySensor(coordinator, d) for d in BINARY_SENSORS if coordinator.has(d.param)
    )


class FlexitBinarySensor(FlexitEntity, BinarySensorEntity):
    entity_description: FlexitBinaryDescription

    def __init__(self, coordinator, description: FlexitBinaryDescription) -> None:
        super().__init__(coordinator, description.key)
        self.entity_description = description
        self._param = description.param

    @property
    def is_on(self) -> bool | None:
        return protocol.as_bool(self.coordinator.value(self._param))
