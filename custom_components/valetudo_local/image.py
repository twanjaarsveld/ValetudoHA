"""One native HA image entity per robot, using the local Valetudo map API."""
from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timezone
from time import monotonic

from homeassistant.components.image import ImageEntity
from homeassistant.core import callback

from .api import ApiError
from .entity import RobotEntity
from .map_image import render_map


_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities([ValetudoMapImage(hass, entry.runtime_data)])


class ValetudoMapImage(RobotEntity, ImageEntity):
    _attr_name = "Map"
    _attr_icon = "mdi:map"
    _attr_content_type = "image/png"

    def __init__(self, hass, coordinator):
        ImageEntity.__init__(self, hass)
        RobotEntity.__init__(self, coordinator, "map")
        self._image: bytes | None = None
        self._map_lock = asyncio.Lock()
        self._map_task: asyncio.Task | None = None
        self._next_fetch = 0.0
        self._removed = False
        self._was_active = False

    @property
    def available(self):
        return super().available and self._image is not None

    async def async_added_to_hass(self):
        await super().async_added_to_hass()
        self.async_on_remove(self._cancel_map_task)
        self._handle_coordinator_update()

    @callback
    def _cancel_map_task(self):
        self._removed = True
        if self._map_task and not self._map_task.done():
            self._map_task.cancel()

    @callback
    def _handle_coordinator_update(self):
        # The existing status coordinator ticks every 15s. Fetch maps separately
        # only for this enabled image entity, and never during software installs.
        super()._handle_coordinator_update()
        active = self.coordinator.data.get("status") in ("cleaning", "returning")
        if active and not self._was_active:
            self._next_fetch = 0.0
        self._was_active = active
        if (self._removed or not self.coordinator.last_update_success
                or self.coordinator.updating or monotonic() < self._next_fetch
                or (self._map_task and not self._map_task.done())):
            return
        self._map_task = self.hass.async_create_task(
            self._refresh_map(), f"Valetudo map {self.coordinator.info.system_id}"
        )

    async def _refresh_map(self):
        async with self._map_lock:
            if self._removed or self.coordinator.updating:
                return
            active = self.coordinator.data.get("status") in ("cleaning", "returning")
            self._next_fetch = monotonic() + (30 if active else 120)
            try:
                raw = await self.coordinator.client.map_data(self.coordinator.info.system_id)
                image = await self.hass.async_add_executor_job(render_map, raw)
            except (ApiError, ValueError, OverflowError, TypeError) as exc:
                _LOGGER.debug("Map unavailable for robot %s: %s", self.coordinator.info.system_id, type(exc).__name__)
                self._image = None
                if not self._removed:
                    self.async_write_ha_state()
                return
            if self._removed:
                return
            if image != self._image:
                self._image = image
                self._attr_image_last_updated = datetime.now(timezone.utc)
                self.async_write_ha_state()

    async def async_image(self):
        return self._image

    async def async_update(self):
        await self._refresh_map()
