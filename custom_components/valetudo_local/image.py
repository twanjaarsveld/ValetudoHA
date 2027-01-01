"""One native live map image per robot, without MQTT."""
from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timezone

from homeassistant.components.image import ImageEntity
from homeassistant.core import callback

from .entity import RobotEntity
from .map_image import MapRenderer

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
        self._wake = asyncio.Event()
        self._render_task: asyncio.Task | None = None
        self._removed = False
        self._renderer = MapRenderer()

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

    async def async_added_to_hass(self):
        await super().async_added_to_hass()
        self.async_on_remove(self._cancel_render_task)
        self.async_on_remove(self.coordinator.map_feed.async_add_listener(self._map_changed))
        self._render_task = self.hass.async_create_background_task(
            self._render_loop(), f"Valetudo map renderer {self.coordinator.info.system_id}"
        )
        self._map_changed()

    @callback
    def _cancel_render_task(self):
        self._removed = True
        if self._render_task and not self._render_task.done():
            self._render_task.cancel()

    @callback
    def _map_changed(self):
        self._wake.set()

    async def _render_loop(self):
        # Position sensors are independent of this PNG rendering worker.
        # If several map events arrive during a render, coalesce to the latest.
        while not self._removed:
            await self._wake.wait()
            self._wake.clear()
            feed = self.coordinator.map_feed
            raw = feed.raw
            if not feed.available or raw is None or raw is self._last_raw:
                continue
            try:
                image = await self.hass.async_add_executor_job(self._renderer.render, raw)
            except (ValueError, OverflowError, TypeError, OSError) as exc:
                _LOGGER.debug("Map frame unavailable for robot %s: %s",
                              self.coordinator.info.system_id, type(exc).__name__)
                continue
            if self._removed or self.coordinator.updating or not self.coordinator.last_update_success:
                continue
            self._last_raw = raw
            if image != self._image:
                self._image = image
                self._attr_image_last_updated = datetime.now(timezone.utc)
                self.async_write_ha_state()

    async def async_image(self):
        return self._image

    async def async_update(self):
        await self.coordinator.map_feed.async_refresh()
        self._map_changed()
