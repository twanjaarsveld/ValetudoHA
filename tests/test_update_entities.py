"""Platform lifecycle regression tests using a minimal HA API stub."""
import asyncio
import importlib
from enum import IntFlag
from pathlib import Path
import sys
import types
import unittest
from unittest.mock import AsyncMock, patch


def module(name, **attrs):
    result = types.ModuleType(name)
    result.__dict__.update(attrs)
    return result


class Features(IntFlag):
    INSTALL = 1
    PROGRESS = 2
    RELEASE_NOTES = 4


class RobotEntity:
    def __init__(self, coordinator, key):
        self.coordinator = coordinator
        self._attr_unique_id = coordinator.info.system_id + "_" + key

    @property
    def available(self):
        return self.coordinator.last_update_success

    async def async_update(self):
        await self.coordinator.async_request_refresh()


class UpdateEntity:
    pass


class ButtonEntity:
    pass


class UpdateEntityTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        package = module("valetudo_local")
        package.__path__ = [str(Path(__file__).resolve().parents[1] / "custom_components" / "valetudo_local")]
        names = {
            "valetudo_local": package,
            "valetudo_local.entity": module("valetudo_local.entity", RobotEntity=RobotEntity),
            "homeassistant": module("homeassistant"),
            "homeassistant.components": module("homeassistant.components"),
            "homeassistant.components.update": module("homeassistant.components.update", UpdateEntity=UpdateEntity, UpdateEntityFeature=Features),
            "homeassistant.components.button": module("homeassistant.components.button", ButtonEntity=ButtonEntity),
            "homeassistant.exceptions": module("homeassistant.exceptions", HomeAssistantError=RuntimeError),
            "homeassistant.helpers": module("homeassistant.helpers"),
            "homeassistant.helpers.entity": module("homeassistant.helpers.entity", EntityCategory=types.SimpleNamespace(CONFIG="config")),
        }
        self.modules = patch.dict(sys.modules, names)
        self.modules.start()
        self.addCleanup(self.modules.stop)
        self.update = importlib.import_module("valetudo_local.update")
        self.button = importlib.import_module("valetudo_local.button")
        self.updater = importlib.import_module("valetudo_local.updater")

    def coordinator(self, updater=None):
        return types.SimpleNamespace(
            data={"updater": updater, "installed_version": "2026.10.0", "status": "docked"},
            info=types.SimpleNamespace(system_id="robot-1"),
            last_update_success=True,
            updating=False,
            voice_busy=False,
            _command_lock=asyncio.Lock(),
            check_interval="weekly",
            last_checked=None,
            async_request_refresh=AsyncMock(),
            check_update=AsyncMock(),
        )

    async def test_entities_exist_and_recover_with_late_updater_state(self):
        c = self.coordinator()
        e = types.SimpleNamespace(runtime_data=c)
        entities = []
        await self.update.async_setup_entry(None, e, entities.extend)
        await self.button.async_setup_entry(None, e, entities.extend)
        update, button = entities
        self.assertEqual(update._attr_unique_id, "robot-1_software_update")
        self.assertEqual(button._attr_unique_id, "robot-1_check_update")
        self.assertTrue(update.available)
        self.assertIsNone(update.latest_version)
        self.assertEqual(update.extra_state_attributes["updater_status"], "unavailable")
        self.assertFalse(button.available)
        c.data["updater"] = {"state": self.updater.DISABLED}
        self.assertTrue(update.available)
        self.assertIsNone(update.latest_version)
        self.assertFalse(button.available)
        c.data["updater"] = {"state": self.updater.READY, "version": "2026.12.0"}
        self.assertTrue(button.available)
        self.assertEqual(update.latest_version, "2026.12.0")
        self.assertTrue(update.version_is_newer(update.latest_version, update.installed_version))
        c.data["updater"] = {"state": self.updater.CURRENT}
        self.assertEqual(update.latest_version, update.installed_version)
        c.last_update_success = False
        self.assertFalse(update.available)

    async def test_explicit_ha_refresh_checks_only_when_safe(self):
        c = self.coordinator({"state": self.updater.IDLE, "busy": False})
        update = self.update.ValetudoUpdate(c)
        await update.async_update()
        c.async_request_refresh.assert_awaited_once()
        c.check_update.assert_awaited_once()
        c.check_update.reset_mock()
        c.data["status"] = "cleaning"
        await update.async_update()
        c.data["status"] = "docked"
        for state in (self.updater.READY, self.updater.DISABLED, self.updater.DOWNLOADING):
            c.data["updater"] = {"state": state, "busy": False}
            await update.async_update()
        c.data["updater"] = {"state": self.updater.IDLE, "busy": True}
        await update.async_update()
        c.check_update.assert_not_awaited()
