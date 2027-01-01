"""Battery, status and maintenance sensors."""
from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorStateClass
from homeassistant.const import PERCENTAGE, UnitOfTime
from homeassistant.core import callback
from homeassistant.helpers.entity import EntityCategory

from .entity import RobotEntity
from .voice import voice_supported


async def async_setup_entry(hass, entry, async_add_entities):
    c = entry.runtime_data
    entities = [
        RobotSensor(c, "battery", "Battery", device_class=SensorDeviceClass.BATTERY, unit=PERCENTAGE,
                    state_class=SensorStateClass.MEASUREMENT),
        RobotSensor(c, "status", "Status"),
        RobotSensor(c, "battery_flag", "Battery status"),
        MapPositionSensor(c, "robot_position", "Robot position", "mdi:robot-vacuum"),
        MapPositionSensor(c, "charger_location", "Charger location", "mdi:ev-station"),
    ]
    if voice_supported(c.info):
        entities.append(VoiceStatusSensor(c))
    if "dock_status" in c.data:
        entities.append(RobotSensor(c, "dock_status", "Dock status"))
    known = set()

    def add_consumables():
        new = []
        for key, data in c.data.get("consumables", {}).items():
            if key not in known:
                known.add(key)
                new.append(Consumable(c, key, data["unit"]))
        if new:
            async_add_entities(new)

    # Some robots return consumables only after a later refresh.
    async_add_entities(entities)
    add_consumables()
    entry.async_on_unload(c.async_add_listener(add_consumables))


class RobotSensor(RobotEntity, SensorEntity):
    def __init__(self, coordinator, key, name, device_class=None, unit=None, state_class=None):
        super().__init__(coordinator, key)
        self.key = key
        self._attr_name = name
        self._attr_device_class = device_class
        self._attr_native_unit_of_measurement = unit
        self._attr_state_class = state_class

    @property
    def native_value(self):
        return self.coordinator.data.get(self.key)


class Consumable(RobotEntity, SensorEntity):
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator, key, unit):
        super().__init__(coordinator, "consumable_" + key)
        self.key = key
        self._attr_name = key.replace("_all", "").replace("_", " ").capitalize() + " remaining"
        self._attr_native_unit_of_measurement = {"minutes": UnitOfTime.MINUTES, "percent": PERCENTAGE}.get(unit)
        if unit == "minutes":
            self._attr_device_class = SensorDeviceClass.DURATION

    @property
    def native_value(self):
        return self.coordinator.data.get("consumables", {}).get(self.key, {}).get("value")


class MapPositionSensor(RobotEntity, SensorEntity):
    """Live position, with map coordinates compatible with floorplan automations."""

    def __init__(self, coordinator, kind, name, icon):
        super().__init__(coordinator, kind)
        self.kind = kind
        self._attr_name = name
        self._attr_icon = icon
        self._last_update = None

    @property
    def available(self):
        return super().available and self.coordinator.map_feed.available

    @property
    def native_value(self):
        position = self.coordinator.map_feed.positions.get(self.kind)
        return position.state if position is not None else None

    @property
    def extra_state_attributes(self):
        position = self.coordinator.map_feed.positions.get(self.kind)
        return position.attributes if position is not None else {}

    async def async_added_to_hass(self):
        await super().async_added_to_hass()
        self.async_on_remove(self.coordinator.map_feed.async_add_listener(self._handle_map))
        self._handle_map()

    @callback
    def _handle_map(self):
        current = (self.available, self.coordinator.map_feed.positions.get(self.kind))
        # Path updates without a position change should not write sensor state.
        if current != self._last_update:
            self._last_update = current
            self.async_write_ha_state()


class VoiceStatusSensor(RobotEntity, SensorEntity):
    _attr_name = "Voice pack status"
    _attr_icon = "mdi:account-voice"
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator):
        super().__init__(coordinator, "voice_pack_status")

    @property
    def native_value(self):
        return (self.coordinator.data.get("voice_pack") or {}).get("status")

    @property
    def extra_state_attributes(self):
        return self.coordinator.data.get("voice_pack") or {}
