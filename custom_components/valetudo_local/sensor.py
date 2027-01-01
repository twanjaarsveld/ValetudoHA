"""Battery, status and maintenance sensors."""
from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorStateClass
from homeassistant.const import PERCENTAGE, UnitOfTime
from homeassistant.helpers.entity import EntityCategory

from .entity import RobotEntity


async def async_setup_entry(hass, entry, async_add_entities):
    c = entry.runtime_data
    entities = [
        RobotSensor(c, "battery", "Battery", device_class=SensorDeviceClass.BATTERY, unit=PERCENTAGE,
                    state_class=SensorStateClass.MEASUREMENT),
        RobotSensor(c, "status", "Status"),
        RobotSensor(c, "battery_flag", "Battery status"),
    ]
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
