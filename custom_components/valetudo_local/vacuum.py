"""Valetudo vacuum controls."""
from homeassistant.components.vacuum import StateVacuumEntity, VacuumActivity, VacuumEntityFeature
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er

from .const import BASIC, DOMAIN, FAN, LOCATE, SEGMENTS
from .entity import RobotEntity
from .voice import voice_supported, ssh_supported


async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities([ValetudoVacuum(entry.runtime_data)])


class ValetudoVacuum(RobotEntity, StateVacuumEntity):
    _attr_name = None

    def __init__(self, coordinator):
        super().__init__(coordinator, "vacuum")
        caps = coordinator.info.capabilities
        self._attr_supported_features = (
            VacuumEntityFeature.STATE | VacuumEntityFeature.START | VacuumEntityFeature.STOP
            | VacuumEntityFeature.PAUSE | VacuumEntityFeature.RETURN_HOME
        )
        if FAN in caps:
            self._attr_supported_features |= VacuumEntityFeature.FAN_SPEED
        if LOCATE in caps:
            self._attr_supported_features |= VacuumEntityFeature.LOCATE
        if SEGMENTS in caps:
            self._attr_supported_features |= VacuumEntityFeature.SEND_COMMAND

    @property
    def activity(self):
        return {
            "idle": VacuumActivity.IDLE, "docked": VacuumActivity.DOCKED,
            "charging": VacuumActivity.DOCKED, "paused": VacuumActivity.PAUSED,
            "returning": VacuumActivity.RETURNING, "cleaning": VacuumActivity.CLEANING,
            "error": VacuumActivity.ERROR,
        }.get(self.coordinator.data.get("status"))

    @property
    def fan_speed(self):
        return self.coordinator.data.get("fan_speed")

    @property
    def fan_speed_list(self):
        return [v for v in self.coordinator.data.get("presets_fan_speed", []) if isinstance(v, str)]

    @property
    def extra_state_attributes(self):
        data = self.coordinator.data
        registry = er.async_get(self.hass)
        map_id = registry.async_get_entity_id("image", DOMAIN, f"{self.coordinator.info.system_id}_map")
        return {key: data.get(key) for key in ("status", "status_flag", "battery_flag")} | {
            "valetudoha": True,
            "valetudoha_locate_supported": LOCATE in self.coordinator.info.capabilities,
            "valetudoha_battery": data.get("battery"),
            "valetudoha_map": map_id,
            "valetudoha_voice_supported": voice_supported(self.coordinator.info),
            "valetudoha_voice_status": data.get("voice_pack"),
            "valetudoha_ssh_supported": ssh_supported(self.coordinator.info),
            "rooms": {str(room["id"]): room.get("name") or f"Room {room['id']}"
                      for room in data.get("segments", [])
                      if isinstance(room, dict) and "id" in room}
        }

    async def async_start(self):
        await self.coordinator.send(BASIC, {"action": "start"})

    async def async_stop(self, **kwargs):
        await self.coordinator.send(BASIC, {"action": "stop"})

    async def async_pause(self):
        await self.coordinator.send(BASIC, {"action": "pause"})

    async def async_return_to_base(self, **kwargs):
        await self.coordinator.send(BASIC, {"action": "home"})

    async def async_locate(self, **kwargs):
        await self.coordinator.send(LOCATE, {"action": "locate"})

    async def async_set_fan_speed(self, fan_speed, **kwargs):
        if fan_speed not in self.fan_speed_list:
            raise HomeAssistantError("Invalid or unavailable suction preset")
        await self.coordinator.send(FAN, {"name": fan_speed}, "/preset")

    async def async_send_command(self, command, params=None, **kwargs):
        if command != "segment_clean" or not isinstance(params, dict):
            raise HomeAssistantError("Use segment_clean with segment_ids, iterations and optional custom_order")
        rooms = params.get("segment_ids")
        if not isinstance(rooms, list) or not rooms or any(not isinstance(x, (str, int)) for x in rooms):
            raise HomeAssistantError("Provide a non-empty list of room IDs")
        iterations = params.get("iterations", 1)
        if type(iterations) is not int or not 1 <= iterations <= 3:
            raise HomeAssistantError("iterations must be between 1 and 3")
        custom_order = params.get("custom_order", False)
        if not isinstance(custom_order, bool):
            raise HomeAssistantError("custom_order must be a boolean")
        await self.coordinator.send(SEGMENTS, {
            "action": "start_segment_action", "segment_ids": [str(x) for x in rooms],
            "iterations": iterations, "customOrder": custom_order,
        })
