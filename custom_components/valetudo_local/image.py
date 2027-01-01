"""One native live map image per robot, without MQTT."""
from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timezone

from homeassistant.components.image import ImageEntity
from homeassistant.core import callback

from .api import ApiError
from .entity import RobotEntity
from .map_image import map_refresh_interval, render_map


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
        self._last_raw: dict | None = None
        self._map_lock = asyncio.Lock()
        self._wake = asyncio.Event()
        self._map_task: asyncio.Task | None = None
        self._removed = False
        self._last_mode = None

    @property
    def available(self):
        return super().available and self._image is not None

    @property
    def entity_picture(self):
        # Also invalidate clients that cache by URL rather than image state.
        url = super().entity_picture
        updated = self._attr_image_last_updated
        if url is not None and updated is not None:
            return f"{url}&v={updated.timestamp():.6f}"
        return url

    def _mode(self):
        return (
            self.coordinator.data.get("status"),
            self.coordinator.last_update_success,
            self.coordinator.updating,
        )

    async def async_added_to_hass(self):
        await super().async_added_to_hass()
        self.async_on_remove(self._cancel_map_task)
        self._last_mode = self._mode()
        # A separate, cancellable loop, not gated by the 15-second state poll.
        self._map_task = self.hass.async_create_background_task(
            self._map_loop(), f"Valetudo map {self.coordinator.info.system_id}"
        )

    @callback
    def _cancel_map_task(self):
        self._removed = True
        if self._map_task and not self._map_task.done():
            self._map_task.cancel()

    @callback
    def _handle_coordinator_update(self):
        super()._handle_coordinator_update()
        mode = self._mode()
        if mode != self._last_mode:
            self._last_mode = mode
            self._wake.set()

    async def _map_loop(self):
        while not self._removed:
            self._wake.clear()
            await self._refresh_map()
            status, online, installing = self._mode()
            delay = map_refresh_interval(status, online, installing, self._image is not None)
            try:
                await asyncio.wait_for(self._wake.wait(), timeout=delay)
            except TimeoutError:
                pass

    async def _refresh_map(self):
        async with self._map_lock:
            if (self._removed or self.coordinator.updating
                    or not self.coordinator.last_update_success):
                return
            try:
                raw = await self.coordinator.client.map_data(self.coordinator.info.system_id)
                if self._removed or self.coordinator.updating:
                    return
                # Avoid re-rendering an unchanged map on every poll.
                if self._image is not None and raw == self._last_raw:
                    return
                image = await self.hass.async_add_executor_job(render_map, raw)
            except (ApiError, ValueError, OverflowError, TypeError, OSError) as exc:
                _LOGGER.debug("Map unavailable for robot %s: %s", self.coordinator.info.system_id, type(exc).__name__)
                self._last_raw = None
                if self._image is not None:
                    self._image = None
                    if not self._removed:
                        self.async_write_ha_state()
                return
            if self._removed or self.coordinator.updating:
                return
            self._last_raw = raw
            if image != self._image:
                self._image = image
                self._attr_image_last_updated = datetime.now(timezone.utc)
                self.async_write_ha_state()

    async def async_image(self):
        return self._image

    async def async_update(self):
        await self._refresh_map()
