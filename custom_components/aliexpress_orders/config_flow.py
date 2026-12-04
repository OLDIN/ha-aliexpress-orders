"""Config flow: the user pastes the `cookie` request header of a logged-in AliExpress page."""

from __future__ import annotations

import secrets
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

import aiohttp
import voluptuous as vol
from homeassistant.components import webhook
from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.aiohttp_client import async_create_clientsession
from homeassistant.helpers.network import NoURLAvailableError
from homeassistant.helpers.selector import TextSelector, TextSelectorConfig
from homeassistant.util import dt as dt_util

from .aliexpress.mtop import (
    AliAuthError,
    AliCaptchaError,
    AliError,
    MtopClient,
    cookie_field,
    format_cookie_header,
    gmt_offsets,
    parse_cookie_header,
)
from .aliexpress.orders import parse_order_page
from .const import (
    CONF_COOKIE,
    CONF_PUSH_TOKEN,
    CONF_PUSH_WEBHOOK_ID,
    DOMAIN,
    LIST_API,
    LIST_APP_KEY,
    LIST_LANG,
    LIST_REFERER,
)

SCHEMA = vol.Schema({vol.Required(CONF_COOKIE): TextSelector(TextSelectorConfig(multiline=True))})


class InvalidCookie(Exception):
    """Nothing that looks like cookies was pasted."""


@dataclass(frozen=True)
class AccountInfo:
    cookie: str  # normalized, with whatever AliExpress refreshed during the check
    unique_id: str | None  # the buyer suffix shared by all order ids, when there are orders


async def validate_cookie(hass: HomeAssistant, raw: str) -> AccountInfo:
    """Ask AliExpress for the first page of orders with these cookies."""
    jar = parse_cookie_header(raw)
    if not jar:
        raise InvalidCookie
    # A session of its own without a cookie jar; HA cleans it up (closing it by hand is not allowed)
    session = async_create_clientsession(hass, cookie_jar=aiohttp.DummyCookieJar())
    client = MtopClient(session, jar)
    data = await client.call(
        LIST_API,
        {
            "statusTab": None,
            "renderType": "init",
            "clientPlatform": "pc",
            "shipToCountry": cookie_field(jar, "aep_usuc_f", "region") or "UA",
            "_lang": LIST_LANG,
            "timeZone": gmt_offsets(dt_util.now())[0],
        },
        app_key=LIST_APP_KEY,
        referer=LIST_REFERER,
    )
    suffixes = {order.order_id[-4:] for order in parse_order_page(data).orders}
    unique_id = suffixes.pop() if len(suffixes) == 1 else None
    return AccountInfo(cookie=format_cookie_header(client.cookies), unique_id=unique_id)


class BrowserExtensionFlow(OptionsFlow):
    """Shows the address and token to paste into the browser extension; creates them on the first visit."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None and not user_input["regenerate"]:
            return self.async_create_entry(data={})
        entry = self.config_entry
        if user_input is not None or CONF_PUSH_TOKEN not in entry.data:
            new = {CONF_PUSH_WEBHOOK_ID: webhook.async_generate_id(), CONF_PUSH_TOKEN: secrets.token_urlsafe(32)}
            self.hass.config_entries.async_update_entry(entry, data={**entry.data, **new})
            self.hass.config_entries.async_schedule_reload(entry.entry_id)  # (re)registers the webhook
        webhook_id = entry.data[CONF_PUSH_WEBHOOK_ID]
        try:
            url = webhook.async_generate_url(self.hass, webhook_id)
        except NoURLAvailableError:
            url = webhook.async_generate_path(webhook_id)
        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema({vol.Required("regenerate", default=False): bool}),
            description_placeholders={"url": url, "token": entry.data[CONF_PUSH_TOKEN]},
        )


class AliExpressOrdersConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> BrowserExtensionFlow:
        return BrowserExtensionFlow()

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            info = await self._validate(user_input[CONF_COOKIE], errors)
            if info is not None:
                if info.unique_id is not None:
                    await self.async_set_unique_id(info.unique_id)
                    self._abort_if_unique_id_configured()
                return self.async_create_entry(title="AliExpress", data={CONF_COOKIE: info.cookie})
        return self.async_show_form(step_id="user", data_schema=SCHEMA, errors=errors)

    async def async_step_reauth(self, entry_data: Mapping[str, Any]) -> ConfigFlowResult:
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        entry = self._get_reauth_entry()
        if user_input is not None:
            info = await self._validate(user_input[CONF_COOKIE], errors)
            if info is not None:
                if entry.unique_id and info.unique_id and info.unique_id != entry.unique_id:
                    errors["base"] = "wrong_account"
                else:
                    return self.async_update_reload_and_abort(entry, data_updates={CONF_COOKIE: info.cookie})
        return self.async_show_form(step_id="reauth_confirm", data_schema=SCHEMA, errors=errors)

    async def _validate(self, raw: str, errors: dict[str, str]) -> AccountInfo | None:
        try:
            return await validate_cookie(self.hass, raw)
        except InvalidCookie:
            errors["base"] = "invalid_cookie"
        except AliAuthError:
            errors["base"] = "invalid_auth"
        except AliCaptchaError:
            errors["base"] = "captcha"
        except AliError:
            errors["base"] = "cannot_connect"
        return None
