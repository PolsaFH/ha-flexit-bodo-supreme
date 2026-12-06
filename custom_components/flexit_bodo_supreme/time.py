"""Silent mode start/end times."""
from __future__ import annotations

from datetime import time

from homeassistant.components.time import TimeEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import FlexitConfigEntry
from . import protocol
from .entity import FlexitEntity
from .protocol import P

# Reads come from the coordinator; writes go one at a time.
PARALLEL_UPDATES = 1

TIMES = (("silent_start", P.SILENT_START), ("silent_end", P.SILENT_END))


async def async_setup_entry(
    hass: HomeAssistant, entry: FlexitConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    coordinator = entry.runtime_data
    async_add_entities(
        FlexitTime(coordinator, key, param) for key, param in TIMES if coordinator.has(param)
    )


class FlexitTime(FlexitEntity, TimeEntity):
    _attr_icon = "mdi:clock-time-four-outline"
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, coordinator, key: str, param: int) -> None:
        super().__init__(coordinator, key)
        self._param = param

    @property
    def native_value(self) -> time | None:
        return protocol.as_time(self.coordinator.value(self._param))

    async def async_set_value(self, value: time) -> None:
        await self.coordinator.async_write({self._param: protocol.time_to_raw(value)})
