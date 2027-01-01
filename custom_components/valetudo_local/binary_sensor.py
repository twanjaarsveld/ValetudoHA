"""Attachment sensors for robots reporting them."""
from homeassistant.components.binary_sensor import BinarySensorEntity

from .entity import RobotEntity

ATTACHMENTS = {"attached_dustbin": "Dustbin attached",
               "attached_watertank": "Water tank attached", "attached_mop": "Mop attached"}


async def async_setup_entry(hass, entry, async_add_entities):
    c = entry.runtime_data
    known = set()

    def add_attachments():
        new = []
        for key, name in ATTACHMENTS.items():
            if key not in known and key in c.data:
                known.add(key)
                new.append(Attachment(c, key, name))
        if new:
            async_add_entities(new)
    add_attachments()
    entry.async_on_unload(c.async_add_listener(add_attachments))


class Attachment(RobotEntity, BinarySensorEntity):
    def __init__(self, coordinator, key, name):
        super().__init__(coordinator, key)
        self.key = key
        self._attr_name = name

    @property
    def is_on(self):
        value = self.coordinator.data.get(self.key)
        return value if isinstance(value, bool) else None
