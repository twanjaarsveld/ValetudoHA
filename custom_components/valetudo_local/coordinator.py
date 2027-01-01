"""Shared polling for all entities belonging to a robot."""
from __future__ import annotations

import asyncio
from datetime import timedelta
import logging
from time import monotonic

from homeassistant.exceptions import ConfigEntryAuthFailed, HomeAssistantError
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import ApiError, AuthenticationError, Client, RobotInfo, consumable_values, state_values
from .updater import Updater, updater_snapshot
from .const import CAP_BASE, CONSUMABLES, PRESETS, SCAN_SECONDS, SEGMENTS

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
        self._running_version = info.version

    async def _async_update_data(self):
        try:
            await self.client.verify(self.info.system_id)
            data = state_values(await self.client.attributes())
            update_state = updater_snapshot(await self.client.optional("/updater/state"))
            data["updater"] = update_state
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
        if self.updating:
            raise HomeAssistantError("Robot is installing a Valetudo update")
        if cap not in self.info.capabilities:
            raise HomeAssistantError("This capability is not supported by this robot")
        try:
            async with self._command_lock:
                if self.updating:
                    raise HomeAssistantError("Robot is installing a Valetudo update")
                await self.client.command(self.info.system_id, cap, payload, suffix)
        except ApiError as exc:
            raise HomeAssistantError(str(exc)) from exc
        await self.async_request_refresh()

    async def check_update(self):
        if self.updating or self._command_lock.locked():
            raise HomeAssistantError("Robot is busy")
        try:
            async with self._command_lock:
                await self.updater.check()
        except ApiError as exc:
            raise HomeAssistantError(str(exc)) from exc
        finally:
            await self.async_request_refresh()

    async def install_update(self, target, report):
        if self.updating or self._command_lock.locked():
            raise HomeAssistantError("Robot is busy")
        self.updating = True
        try:
            async with self._command_lock:
                await self.updater.install(target, report)
                self._running_version = target
                self._last_extended = -1000.0
        except ApiError as exc:
            raise HomeAssistantError(str(exc)) from exc
        finally:
            self.updating = False
            await self.async_request_refresh()
