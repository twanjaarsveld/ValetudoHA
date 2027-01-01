"""Valetudo Local Home Assistant integration."""
import logging
from pathlib import Path

from homeassistant.components.frontend import add_extra_js_url
from homeassistant.components.http import StaticPathConfig
from homeassistant.components.lovelace.const import LOVELACE_DATA
from homeassistant.components.lovelace.resources import ResourceStorageCollection
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_URL, CONF_USERNAME, CONF_PASSWORD, Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed, ConfigEntryNotReady
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.storage import Store

from .const import DOMAIN
from .voice_http import register_voice_views
from .card_resources import CARD_PATH, CARD_URL, ROBOT_ICON_PATH, async_ensure_card_resource

from .api import ApiError, AuthenticationError, Client
from .coordinator import RobotCoordinator

_LOGGER = logging.getLogger(__name__)

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

PLATFORMS = [Platform.VACUUM, Platform.SENSOR, Platform.SELECT, Platform.BINARY_SENSOR, Platform.BUTTON, Platform.UPDATE, Platform.IMAGE]


async def async_setup(hass: HomeAssistant, config: dict) -> bool:
    """Serve the bundled Lovelace card and load it without extra resources."""
    integration_path = Path(__file__).parent
    register_voice_views(hass)
    await hass.http.async_register_static_paths([
        StaticPathConfig("/valetudoha/voice-manager.js", str(integration_path / "frontend" / "voice-manager.js"), False),
        StaticPathConfig(CARD_PATH, str(integration_path / "frontend" / "valetudoha-card.js"), False),
        StaticPathConfig(ROBOT_ICON_PATH, str(integration_path / "brand" / "dark_icon.png"), True),
    ])
    # The dashboard loader waits for Lovelace resources before creating cards.
    # This avoids relying solely on global frontend modules in cached apps.
    resources = hass.data[LOVELACE_DATA].resources
    if isinstance(resources, ResourceStorageCollection):
        try:
            await async_ensure_card_resource(resources)
            return True
        except Exception:
            _LOGGER.exception("Could not register the ValetudoHA dashboard resource; using frontend module fallback")
    # YAML resources are user-managed. Never modify configuration.yaml.
    add_extra_js_url(hass, CARD_URL)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    client = Client(async_get_clientsession(hass), entry.data[CONF_URL],
                    entry.data.get(CONF_USERNAME, ""), entry.data.get(CONF_PASSWORD, ""))
    try:
        info = await client.identify()
        if info.system_id != entry.unique_id:
            raise ApiError("The configured address belongs to a different robot")
    except AuthenticationError as exc:
        raise ConfigEntryAuthFailed from exc
    except ApiError as exc:
        raise ConfigEntryNotReady(str(exc)) from exc

    coordinator = RobotCoordinator(hass, entry, client, info)
    await coordinator.async_load_schedule()
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_create_background_task(
        hass, coordinator.async_automatic_update_loop(), f"{DOMAIN} update checks: {entry.entry_id}"
    )
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def async_remove_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    await Store(hass, 1, f"{DOMAIN}.{entry.entry_id}.update_check").async_remove()
    await Store(hass, 1, f"{DOMAIN}.{entry.entry_id}.ssh_audio", private=True).async_remove()
