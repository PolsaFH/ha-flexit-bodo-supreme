"""Base entity."""
from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN, MANUFACTURER, MODEL
from .coordinator import FlexitCoordinator


class FlexitEntity(CoordinatorEntity[FlexitCoordinator]):
    """Common device info. Unique ids are '<device id>_<key>', as in v0.1.0."""

    _attr_has_entity_name = True
    # Set by subclasses: the parameter whose presence decides availability.
    _param: int | None = None

    def __init__(self, coordinator: FlexitCoordinator, key: str) -> None:
        super().__init__(coordinator)
        device_id = coordinator.client.device_id
        self._attr_unique_id = f"{device_id}_{key}"
        self._attr_translation_key = key
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, device_id)},
            name=coordinator.entry.title,
            manufacturer=MANUFACTURER,
            model=MODEL,
            sw_version=coordinator.firmware,
            suggested_area="Bad",
        )

    @property
    def available(self) -> bool:
        if not super().available:
            return False
        return self._param is None or self.coordinator.value(self._param) is not None
