"""Shared polling for all entities belonging to a robot."""
from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
import logging
from time import monotonic, time

from homeassistant.exceptions import ConfigEntryAuthFailed, HomeAssistantError
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .map_feed import MapFeed
from .voice import VOICE, voice_supported, voice_snapshot
from .api import ApiError, AuthenticationError, Client, RobotInfo, consumable_values, state_values
from .updater import Updater, updater_snapshot
from .update_schedule import (
    CONF_UPDATE_INTERVAL, UpdateCheckSchedule, interval_choice, eligible_for_check,
)
from .const import DOMAIN, CAP_BASE, CONSUMABLES, PRESETS, SCAN_SECONDS, SEGMENTS

_LOGGER = logging.getLogger(__name__)


class RobotCoordinator(DataUpdateCoordinator):
    def __init__(self, hass, entry, client: Client, info: RobotInfo):
        super().__init__(hass, _LOGGER, config_entry=entry,
                         name=info.name, update_interval=timedelta(seconds=SCAN_SECONDS))
        self.client = client
        self.info = info
        self._extended: dict = {}
        self._last_extended = -1000.0
        self._command_lock = asyncio.Lock()
        self.updater = Updater(client, info.system_id)
        self.updating = False
        self._voice_pending_until = 0
        self.map_feed = MapFeed(hass, self)
        self._running_version = info.version
        self._entry = entry
        self.schedule = UpdateCheckSchedule()
        self._schedule_store = Store(hass, 1, f"{DOMAIN}.{entry.entry_id}.update_check")

    @property
    def voice_busy(self):
        voice = (self.data or {}).get("voice_pack") or {}
        return monotonic() < self._voice_pending_until or voice.get("status") in ("downloading", "installing")

    @property
    def check_interval(self):
        return interval_choice(self._entry.options.get(CONF_UPDATE_INTERVAL))

    @property
    def last_checked(self):
        if self.schedule.last_checked is None:
            return None
        return datetime.fromtimestamp(self.schedule.last_checked, timezone.utc).isoformat()

    async def async_load_schedule(self):
        try:
            self.schedule.restore(await self._schedule_store.async_load())
        except (OSError, HomeAssistantError):
            _LOGGER.warning("Could not load update check schedule for %s", self.info.name)

    async def _record_update_check(self):
        self.schedule.succeeded(time())
        try:
            await self._schedule_store.async_save({"last_checked": self.schedule.last_checked})
        except (OSError, HomeAssistantError):
            _LOGGER.warning("Could not save update check schedule for %s", self.info.name)

    async def async_automatic_update_check(self):
        if (not self.schedule.due(self.check_interval, time(), ((self.data or {}).get("updater") or {}).get("state"))
                or not self.last_update_success or self.updating
                or self.voice_busy or self._command_lock.locked() or not eligible_for_check(self.data)):
            return
        try:
            await self.check_update()
        except HomeAssistantError as exc:
            self.schedule.failed(time())
            _LOGGER.debug("Automatic update check for %s deferred: %s", self.info.name, exc)

    async def async_automatic_update_loop(self):
        # The config entry owns this task and cancels it on unload.
        await asyncio.sleep(30)
        while True:
            try:
                await self.async_automatic_update_check()
            except Exception:
                # A failed check must not stop subsequent scheduled checks.
                self.schedule.failed(time())
                _LOGGER.exception("Unexpected automatic update check failure for %s", self.info.name)
            await asyncio.sleep(300)


    async def _async_update_data(self):
        try:
            await self.client.verify(self.info.system_id)
            data = state_values(await self.client.attributes())
            update_state = updater_snapshot(await self.client.optional("/updater/state"))
            data["updater"] = update_state
            if voice_supported(self.info):
                data["voice_pack"] = voice_snapshot(await self.client.optional(CAP_BASE + VOICE))
                if (data["voice_pack"] or {}).get("status") in ("downloading", "installing"):
                    self._voice_pending_until = 0
            if update_state and update_state["current"]:
                self._running_version = update_state["current"]
            if monotonic() - self._last_extended >= 60:
                queries = {
                    "presets_" + key: CAP_BASE + cap + "/presets"
                    for cap, key in PRESETS.items() if cap in self.info.capabilities
                }
                if SEGMENTS in self.info.capabilities:
                    queries["segments"] = CAP_BASE + SEGMENTS
                if CONSUMABLES in self.info.capabilities:
                    queries["consumables"] = CAP_BASE + CONSUMABLES
                queries["version_info"] = "/valetudo/version"
                queries["update_config"] = "/updater/config"
                responses = await asyncio.gather(*(self.client.optional(path) for path in queries.values()))
                extended = {}
                for key, value in zip(queries, responses):
                    if key in ("version_info", "update_config"):
                        if isinstance(value, dict):
                            extended[key] = value
                    elif key == "consumables":
                        extended[key] = consumable_values(value)
                    elif isinstance(value, list):
                        extended[key] = value
                    else:
                        extended[key] = self._extended.get(key, [])
                self._extended = extended
                self._last_extended = monotonic()
            version_info = self._extended.get("version_info", {})
            provider = self._extended.get("update_config", {}).get("updateProvider")
            if not (update_state and update_state["current"]):
                version = version_info.get("commit" if provider == "github_nightly" else "release")
                if version:
                    self._running_version = version
            # Keep internal update configuration out of entity attributes.
            data["installed_version"] = self._running_version
            return {**data, **self._extended}
        except AuthenticationError as exc:
            raise ConfigEntryAuthFailed from exc
        except ApiError as exc:
            raise UpdateFailed(str(exc)) from exc

    async def send(self, cap: str, payload: dict, suffix: str = ""):
        if self.updating or self.voice_busy:
            raise HomeAssistantError("Robot is installing an update or voice pack")
        if cap not in self.info.capabilities:
            raise HomeAssistantError("This capability is not supported by this robot")
        try:
            async with self._command_lock:
                if self.updating or self.voice_busy:
                    raise HomeAssistantError("Robot is installing an update or voice pack")
                await self.client.command(self.info.system_id, cap, payload, suffix)
        except ApiError as exc:
            raise HomeAssistantError(str(exc)) from exc
        await self.async_request_refresh()

    async def check_update(self):
        if self.updating or self.voice_busy or self._command_lock.locked():
            raise HomeAssistantError("Robot is busy")
        try:
            async with self._command_lock:
                await self.updater.check()
                await self._record_update_check()
        except ApiError as exc:
            raise HomeAssistantError(str(exc)) from exc
        finally:
            await self.async_request_refresh()

    async def install_update(self, target, report):
        if self.updating or self.voice_busy or self._command_lock.locked():
            raise HomeAssistantError("Robot is busy")
        self.updating = True
        self.async_update_listeners()
        try:
            async with self._command_lock:
                await self.updater.install(target, report)
                self._running_version = target
                self._last_extended = -1000.0
        except ApiError as exc:
            raise HomeAssistantError(str(exc)) from exc
        finally:
            self.updating = False
            self.async_update_listeners()
            await self.async_request_refresh()
