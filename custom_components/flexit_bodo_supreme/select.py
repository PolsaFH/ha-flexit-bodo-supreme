"""Selects: control modes and airflow levels."""
from __future__ import annotations

from dataclasses import dataclass

from homeassistant.components.select import SelectEntity, SelectEntityDescription
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import FlexitConfigEntry
from . import protocol
from .entity import FlexitEntity
from .protocol import P

# Reads come from the coordinator; writes go one at a time.
PARALLEL_UPDATES = 1

# option -> raw value
CONTROL_MODES = {"off": 0, "auto": 1, "manual": 2}
TEMPERATURE_MODES = {"off": 0, "on": 1, "inverted": 2}
AIRFLOW_HIGH = {"60": 3, "90": 4, "115": 5}
AIRFLOW_MOTION = {"40": 2, "60": 3, "90": 4, "115": 5}
AIRFLOW_LOW = {"20": 1, "40": 2, "60": 3}


@dataclass(frozen=True, kw_only=True)
class FlexitSelectDescription(SelectEntityDescription):
    param: int
    mapping: dict[str, int]


SELECTS: tuple[FlexitSelectDescription, ...] = (
    FlexitSelectDescription(key="humidity_control", param=P.HUMIDITY_CONTROL, mapping=CONTROL_MODES, icon="mdi:water-percent"),
    FlexitSelectDescription(key="airflow_humidity", param=P.AIRFLOW_HUMIDITY, mapping=AIRFLOW_HIGH, icon="mdi:fan-chevron-up", entity_category=EntityCategory.CONFIG),
    FlexitSelectDescription(key="air_quality_control", param=P.AIR_QUALITY_CONTROL, mapping=CONTROL_MODES, icon="mdi:air-filter", entity_category=EntityCategory.CONFIG),
    FlexitSelectDescription(key="airflow_air_quality", param=P.AIRFLOW_AIR_QUALITY, mapping=AIRFLOW_HIGH, icon="mdi:fan-chevron-up", entity_category=EntityCategory.CONFIG),
    FlexitSelectDescription(key="temperature_control", param=P.TEMPERATURE_CONTROL, mapping=TEMPERATURE_MODES, icon="mdi:thermometer", entity_category=EntityCategory.CONFIG),
    FlexitSelectDescription(key="airflow_temperature", param=P.AIRFLOW_TEMPERATURE, mapping=AIRFLOW_HIGH, icon="mdi:fan-chevron-up", entity_category=EntityCategory.CONFIG),
    FlexitSelectDescription(key="airflow_motion", param=P.AIRFLOW_MOTION, mapping=AIRFLOW_MOTION, icon="mdi:fan-chevron-up", entity_category=EntityCategory.CONFIG),
    FlexitSelectDescription(key="airflow_24h", param=P.AIRFLOW_24H, mapping=AIRFLOW_LOW, icon="mdi:fan-clock", entity_category=EntityCategory.CONFIG),
    FlexitSelectDescription(key="airflow_interval", param=P.AIRFLOW_INTERVAL, mapping=AIRFLOW_LOW, icon="mdi:fan-clock", entity_category=EntityCategory.CONFIG),
)


async def async_setup_entry(
    hass: HomeAssistant, entry: FlexitConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    coordinator = entry.runtime_data
    async_add_entities(
        FlexitSelect(coordinator, d) for d in SELECTS if coordinator.has(d.param)
    )


class FlexitSelect(FlexitEntity, SelectEntity):
    entity_description: FlexitSelectDescription

    def __init__(self, coordinator, description: FlexitSelectDescription) -> None:
        super().__init__(coordinator, description.key)
        self.entity_description = description
        self._param = description.param
        self._attr_options = list(description.mapping)

    @property
    def current_option(self) -> str | None:
        raw = protocol.as_uint(self.coordinator.value(self._param))
        for option, value in self.entity_description.mapping.items():
            if value == raw:
                return option
        return None

    async def async_select_option(self, option: str) -> None:
        await self.coordinator.async_write({self._param: self.entity_description.mapping[option]})
