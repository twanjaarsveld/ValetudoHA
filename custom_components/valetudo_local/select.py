"""Model-dependent suction, water and cleaning mode selections."""
from homeassistant.components.select import SelectEntity
from homeassistant.exceptions import HomeAssistantError

from .const import PRESETS
from .entity import RobotEntity

NAMES = {"fan_speed": "Suction power", "water_grade": "Water level", "operation_mode": "Cleaning mode"}


async def async_setup_entry(hass, entry, async_add_entities):
    c = entry.runtime_data
    async_add_entities([Preset(c, cap, key) for cap, key in PRESETS.items() if cap in c.info.capabilities])


class Preset(RobotEntity, SelectEntity):
    def __init__(self, coordinator, cap, key):
        super().__init__(coordinator, key)
        self.cap = cap
        self.key = key
        self._attr_name = NAMES[key]

    @property
    def current_option(self):
        value = self.coordinator.data.get(self.key)
        return value if value in self.options else None

    @property
    def options(self):
        return [x for x in self.coordinator.data.get("presets_" + self.key, []) if isinstance(x, str)]

    @property
    def available(self):
        return super().available and bool(self.options)

    async def async_select_option(self, option):
        if option not in self.options:
            raise HomeAssistantError("Invalid or unavailable preset")
        await self.coordinator.send(self.cap, {"name": option}, "/preset")
