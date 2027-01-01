"""A single, shared local map feed per robot for image and position entities."""
from __future__ import annotations

import asyncio
import logging
from contextlib import aclosing
from dataclasses import dataclass
import math
from time import monotonic

from .api import ApiError
from .map_image import map_refresh_interval

_LOGGER = logging.getLogger(__name__)
STREAM_RETRY_SECONDS = 60


@dataclass(frozen=True)
class MapPosition:
    x: int | float
    y: int | float
    angle: int | float | None = None

    @property
    def state(self):
        return f"{self.x}, {self.y}"

    @property
    def attributes(self):
        attrs = {"x": self.x, "y": self.y}
        if self.angle is not None:
            attrs["angle"] = self.angle
        return attrs


def _coordinate(value):
    return type(value) in (int, float) and abs(value) <= 1e9 and math.isfinite(value)


def extract_positions(raw):
    """Expose the robot's map coordinates, not image pixels or GPS positions.

    The state and x/y/angle attributes match the interface popularized by
    Tom-Finke/valetudo-map-position, but use the existing HTTP map feed.
    """
    result = {}
    entities = raw.get("entities") if isinstance(raw, dict) else None
    if not isinstance(entities, list):
        return result
    for entity in entities[:2000]:
        if not isinstance(entity, dict) or entity.get("__class", "PointMapEntity") != "PointMapEntity":
            continue
        kind = entity.get("type")
        if kind not in ("robot_position", "charger_location") or kind in result:
            continue
        points = entity.get("points")
        if (not isinstance(points, list) or len(points) < 2
                or not _coordinate(points[0]) or not _coordinate(points[1])):
            continue
        meta = entity.get("metaData")
        angle = meta.get("angle") if isinstance(meta, dict) else None
        result[kind] = MapPosition(points[0], points[1], angle if _coordinate(angle) else None)
    return result


class MapFeed:
    """One SSE connection or REST poller regardless of the entity count.

    Start when the first map or position entity subscribes; cancel when the
    last is removed. Position listeners are updated before image rendering.
    """

    def __init__(self, hass, coordinator):
        self.hass = hass
        self.coordinator = coordinator
        self.raw = None
        self.positions = {}
        self.available = False
        self._listeners = set()
        self._task = None
        self._remove_parent_listener = None
        self._wake = asyncio.Event()
        self._fetch_lock = asyncio.Lock()
        self._last_mode = None

    def async_add_listener(self, listener):
        self._listeners.add(listener)
        if self._task is None or self._task.done():
            self._last_mode = self._mode()
            if self._remove_parent_listener is None:
                self._remove_parent_listener = self.coordinator.async_add_listener(self._handle_parent)
            self._task = self.hass.async_create_background_task(
                self._run(), f"Valetudo map {self.coordinator.info.system_id}"
            )

        def remove():
            self._listeners.discard(listener)
            if not self._listeners:
                self._stop()

        return remove

    def _stop(self):
        if self._remove_parent_listener:
            self._remove_parent_listener()
            self._remove_parent_listener = None
        if self._task and not self._task.done():
            self._task.cancel()
        self._task = None
        self.available = False

    def _mode(self):
        return (
            self.coordinator.data.get("status"),
            self.coordinator.last_update_success,
            self.coordinator.updating,
        )

    def _handle_parent(self):
        mode = self._mode()
        if mode != self._last_mode:
            self._last_mode = mode
            self._wake.set()
        if not self._can_refresh() and self.available:
            self.available = False
            self._notify()

    def _can_refresh(self):
        return (bool(self._listeners) and not self.coordinator.updating
                and self.coordinator.last_update_success)

    def _notify(self):
        for listener in tuple(self._listeners):
            try:
                listener()
            except Exception:
                _LOGGER.exception("Valetudo map listener failed")

    def _publish(self, raw):
        if not self._can_refresh():
            return
        if not isinstance(raw, dict):
            return
        if self.available and raw == self.raw:
            return
        self.raw = raw
        self.positions = extract_positions(raw)
        self.available = True
        self._notify()

    async def async_refresh(self):
        async with self._fetch_lock:
            if not self._can_refresh():
                return
            try:
                raw = await self.coordinator.client.map_data(self.coordinator.info.system_id)
                self._publish(raw)
            except ApiError as exc:
                _LOGGER.debug("Map REST request failed for %s: %s",
                              self.coordinator.info.system_id, type(exc).__name__)
                if self.available:
                    self.available = False
                    self._notify()

    async def _run(self):
        retry_at = 0.0
        while self._listeners:
            self._wake.clear()
            await self.async_refresh()
            if self._wake.is_set():
                continue
            if self._can_refresh() and monotonic() >= retry_at:
                try:
                    interrupted = await self._stream_until_mode_change()
                except (ApiError, TimeoutError) as exc:
                    _LOGGER.debug("Live map stream for %s disconnected; using REST: %s",
                                  self.coordinator.info.system_id, type(exc).__name__)
                    interrupted = False
                if interrupted:
                    continue
                # Unsupported streams and network outages must not busy-loop.
                retry_at = monotonic() + STREAM_RETRY_SECONDS
                continue
            status, online, installing = self._mode()
            delay = map_refresh_interval(status, online, installing, self.available)
            try:
                await asyncio.wait_for(self._wake.wait(), timeout=delay)
            except TimeoutError:
                pass

    async def _stream_until_mode_change(self):
        stream = asyncio.create_task(self._listen_map())
        changed = asyncio.create_task(self._wake.wait())
        try:
            done, _ = await asyncio.wait((stream, changed), return_when=asyncio.FIRST_COMPLETED)
            if stream in done:
                await stream
                return False
            return True
        finally:
            for task in (stream, changed):
                if not task.done():
                    task.cancel()
            await asyncio.gather(stream, changed, return_exceptions=True)

    async def _listen_map(self):
        status, _, _ = self._mode()
        # Heartbeats can continue without maps. Revert to polling if map events
        # stop while moving; a docked robot may not update for minutes.
        event_timeout = 180 if status in ("docked", "charging", "idle", "paused") else 30
        updates = self.coordinator.client.map_updates(self.coordinator.info.system_id)
        async with aclosing(updates):
            while self._can_refresh():
                try:
                    raw = await asyncio.wait_for(anext(updates), timeout=event_timeout)
                except StopAsyncIteration:
                    return
                self._publish(raw)
