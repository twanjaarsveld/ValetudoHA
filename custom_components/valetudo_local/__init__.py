"""Valetudo Local Home Assistant integration."""
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_URL, CONF_USERNAME, CONF_PASSWORD, Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed, ConfigEntryNotReady
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import ApiError, AuthenticationError, Client
from .coordinator import RobotCoordinator

PLATFORMS = [Platform.VACUUM, Platform.SENSOR, Platform.SELECT, Platform.BINARY_SENSOR, Platform.BUTTON, Platform.UPDATE]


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
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
