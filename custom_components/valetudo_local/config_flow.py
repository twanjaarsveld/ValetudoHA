"""Automatic mDNS setup, optional subnet search, and manual fallback."""
from __future__ import annotations

from homeassistant import config_entries
from homeassistant.core import callback
from homeassistant.components import network
from homeassistant.const import CONF_URL, CONF_USERNAME, CONF_PASSWORD
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.service_info.zeroconf import ZeroconfServiceInfo
from homeassistant.helpers.selector import TextSelector, TextSelectorConfig, TextSelectorType

import voluptuous as vol

from .api import ApiError, AuthenticationError, Client, RobotInfo, normalize_url
from .const import DOMAIN
from .update_schedule import CONF_UPDATE_INTERVAL, interval_choice
from .discovery import adapter_networks, scan, validated_network


class ValetudoLocalFlow(config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 1

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        return ValetudoOptionsFlow()

    def __init__(self):
        self.url = ""
        self.username = ""
        self.password = ""
        self.info: RobotInfo | None = None

    def client(self):
        return Client(async_get_clientsession(self.hass), self.url, self.username, self.password)

    def data(self):
        return {CONF_URL: self.url, CONF_USERNAME: self.username, CONF_PASSWORD: self.password}

    async def validate(self):
        self.info = await self.client().identify()
        await self.client().attributes()

    async def finish(self, *, update_existing=False):
        await self.async_set_unique_id(self.info.system_id)
        if update_existing:
            self._abort_if_unique_id_configured(updates={CONF_URL: self.url})
        else:
            self._abort_if_unique_id_configured()
        return self.async_create_entry(title=self.info.name, data=self.data())

    async def async_step_user(self, user_input=None):
        return self.async_show_menu(step_id="user", menu_options=["scan", "manual"])

    async def async_step_zeroconf(self, discovery_info: ZeroconfServiceInfo):
        host = discovery_info.host
        if ":" in host and not host.startswith("["):
            host = f"[{host}]"
        self.url = normalize_url(f"http://{host}:{discovery_info.port or 80}")
        # Stored authentication may already exist for this IP.
        for entry in self._async_current_entries():
            if entry.data.get(CONF_URL) == self.url:
                self.username = entry.data.get(CONF_USERNAME, "")
                self.password = entry.data.get(CONF_PASSWORD, "")
                break
        try:
            await self.validate()
        except AuthenticationError:
            self.context["title_placeholders"] = {"name": discovery_info.name.split("._valetudo")[0]}
            return await self.async_step_manual()
        except ApiError:
            return self.async_abort(reason="cannot_connect")
        await self.async_set_unique_id(self.info.system_id)
        self._abort_if_unique_id_configured(updates={CONF_URL: self.url})
        self.context["title_placeholders"] = {"name": self.info.name}
        return await self.async_step_confirm()

    async def async_step_confirm(self, user_input=None):
        if user_input is not None:
            return await self.finish(update_existing=self.source == config_entries.SOURCE_ZEROCONF)
        return self.async_show_form(
            step_id="confirm", data_schema=vol.Schema({}),
            description_placeholders={"name": self.info.name, "url": self.url},
        )

    async def async_step_manual(self, user_input=None):
        errors = {}
        if user_input is not None:
            self.username = user_input.get(CONF_USERNAME, "")
            self.password = user_input.get(CONF_PASSWORD, "")
            try:
                self.url = normalize_url(user_input[CONF_URL])
                await self.validate()
            except AuthenticationError:
                errors["base"] = "invalid_auth"
            except ApiError:
                errors["base"] = "cannot_connect"
            else:
                return await self.finish()
        return self.async_show_form(
            step_id="manual", errors=errors,
            data_schema=vol.Schema({
                vol.Required(CONF_URL, default=self.url): str,
                vol.Optional(CONF_USERNAME, default=self.username): str,
                vol.Optional(CONF_PASSWORD, default=""): TextSelector(
                    TextSelectorConfig(type=TextSelectorType.PASSWORD)),
            }),
        )

    async def async_step_scan(self, user_input=None):
        errors = {}
        if user_input is not None:
            cidr = user_input.get("subnet", "").strip()
            try:
                networks = [validated_network(cidr)] if cidr else adapter_networks(
                    await network.async_get_adapters(self.hass))
                if not networks:
                    raise ValueError
            except ValueError:
                errors["base"] = "invalid_subnet"
            else:
                entries = {entry.unique_id for entry in self._async_current_entries()}
                results = await scan(async_get_clientsession(self.hass), networks)
                found = [(url, info) for url, info in results
                         if info is not None and info.system_id not in entries]
                if found:
                    # Each robot has its own confirmation card, just like mDNS discovery.
                    for url, info in found:
                        await self.hass.config_entries.flow.async_init(
                            DOMAIN, context={"source": config_entries.SOURCE_INTEGRATION_DISCOVERY},
                            data={CONF_URL: url},
                        )
                    return self.async_abort(
                        reason="scan_complete",
                        description_placeholders={"count": str(len(found))},
                    )
                errors["base"] = "none_found"
        return self.async_show_form(
            step_id="scan", errors=errors,
            data_schema=vol.Schema({vol.Optional("subnet", default=""): str}),
        )

    async def async_step_integration_discovery(self, discovery_info):
        self.url = discovery_info[CONF_URL]
        try:
            await self.validate()
        except ApiError:
            return self.async_abort(reason="cannot_connect")
        await self.async_set_unique_id(self.info.system_id)
        self._abort_if_unique_id_configured()
        self.context["title_placeholders"] = {"name": self.info.name}
        return await self.async_step_confirm()

    async def async_step_reconfigure(self, user_input=None):
        entry = self._get_reconfigure_entry()
        errors = {}
        if user_input is not None:
            try:
                self.url = normalize_url(user_input[CONF_URL])
                self.username = user_input.get(CONF_USERNAME, "")
                self.password = user_input.get(CONF_PASSWORD, "")
                await self.validate()
                if self.info.system_id != entry.unique_id:
                    errors["base"] = "wrong_robot"
                else:
                    return self.async_update_reload_and_abort(entry, data_updates=self.data())
            except AuthenticationError:
                errors["base"] = "invalid_auth"
            except ApiError:
                errors["base"] = "cannot_connect"
        return self.async_show_form(step_id="reconfigure", errors=errors, data_schema=vol.Schema({
            vol.Required(CONF_URL, default=entry.data[CONF_URL]): str,
            vol.Optional(CONF_USERNAME, default=entry.data.get(CONF_USERNAME, "")): str,
            vol.Optional(CONF_PASSWORD, default=""): TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD)),
        }))

    async def async_step_reauth(self, entry_data):
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(self, user_input=None):
        entry = self._get_reauth_entry()
        errors = {}
        if user_input is not None:
            try:
                self.url = entry.data[CONF_URL]
                self.username = user_input.get(CONF_USERNAME, "")
                self.password = user_input.get(CONF_PASSWORD, "")
                await self.validate()
                if self.info.system_id != entry.unique_id:
                    errors["base"] = "wrong_robot"
                else:
                    return self.async_update_reload_and_abort(entry, data_updates=self.data())
            except AuthenticationError:
                errors["base"] = "invalid_auth"
            except ApiError:
                errors["base"] = "cannot_connect"
        return self.async_show_form(step_id="reauth_confirm", errors=errors,
            data_schema=vol.Schema({
                vol.Optional(CONF_USERNAME, default=entry.data.get(CONF_USERNAME, "")): str,
                vol.Optional(CONF_PASSWORD, default=""): TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD)),
            }))


class ValetudoOptionsFlow(config_entries.OptionsFlow):
    async def async_step_init(self, user_input=None):
        if user_input is not None:
            return self.async_create_entry(
                title="", data={**self.config_entry.options, **user_input}
            )
        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema({
                vol.Required(
                    CONF_UPDATE_INTERVAL,
                    default=interval_choice(self.config_entry.options.get(CONF_UPDATE_INTERVAL)),
                ): vol.In({
                    "weekly": "Every week",
                    "daily": "Every day",
                    "hourly": "Every hour",
                    "off": "Manual only",
                }),
            }),
        )
