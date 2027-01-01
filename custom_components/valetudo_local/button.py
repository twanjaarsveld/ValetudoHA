"""Manual check in addition to the configurable automatic schedule."""
from homeassistant.components.button import ButtonEntity
from homeassistant.helpers.entity import EntityCategory

from .entity import RobotEntity
from .updater import DISABLED


async def async_setup_entry(hass, entry, async_add_entities):
    # Keep the button in the device registry even if the updater is temporarily
    # inaccessible. It becomes available automatically when the endpoint returns.
    async_add_entities([CheckUpdate(entry.runtime_data)])

class CheckUpdate(RobotEntity, ButtonEntity):
    _attr_name = "Check for Valetudo updates"
    _attr_entity_category = EntityCategory.CONFIG
    _attr_icon = "mdi:update"

    def __init__(self, coordinator):
        super().__init__(coordinator, "check_update")

    @property
    def available(self):
        updater = self.coordinator.data.get("updater") or {}
        return super().available and bool(updater) and updater.get("state") != DISABLED

    async def async_press(self):
        await self.coordinator.check_update()
