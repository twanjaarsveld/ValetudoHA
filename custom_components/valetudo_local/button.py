"""Manual check in addition to the configurable automatic schedule."""
from homeassistant.components.button import ButtonEntity
from homeassistant.helpers.entity import EntityCategory

from .entity import RobotEntity
from .updater import DISABLED


async def async_setup_entry(hass, entry, async_add_entities):
    c = entry.runtime_data
    added = False

    def add_button():
        nonlocal added
        if not added and c.data.get("updater") and c.data["updater"]["state"] != DISABLED:
            added = True
            async_add_entities([CheckUpdate(c)])
    add_button()
    entry.async_on_unload(c.async_add_listener(add_button))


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
