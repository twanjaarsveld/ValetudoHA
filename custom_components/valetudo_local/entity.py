"""Device and entity identity."""
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN


class RobotEntity(CoordinatorEntity):
    _attr_has_entity_name = True

    def __init__(self, coordinator, key):
        super().__init__(coordinator)
        info = coordinator.info
        self._attr_unique_id = f"{info.system_id}_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, info.system_id)},
            name=info.name,
            manufacturer=info.manufacturer,
            model=info.model,
            sw_version=info.version,
            configuration_url=coordinator.client.url,
        )
