"""Cookies pushed by the browser extension.

The channel can only replace the cookies of its own account: a secret webhook address plus a bearer token,
and AliExpress must confirm the cookies belong to the same buyer. Nothing can be read through it.
"""

from __future__ import annotations

import hmac
import json
import logging
from http import HTTPStatus
from typing import TYPE_CHECKING

from aiohttp import web
from homeassistant.components import webhook
from homeassistant.config_entries import SOURCE_REAUTH, ConfigEntryState
from homeassistant.core import HomeAssistant, callback
from homeassistant.util import dt as dt_util

from .aliexpress.mtop import AliAuthError, AliCaptchaError, AliError, parse_cookie_header
from .config_flow import AccountInfo, InvalidCookie, validate_cookie
from .const import CONF_COOKIE, CONF_PUSH_TOKEN, CONF_PUSH_WEBHOOK_ID, DOMAIN, PUSH_MAX_BYTES, PUSH_MIN_INTERVAL

if TYPE_CHECKING:
    from . import AliExpressOrdersConfigEntry

_LOGGER = logging.getLogger(__name__)


@callback
def async_register_push(hass: HomeAssistant, entry: AliExpressOrdersConfigEntry) -> None:
    """Nothing listens until the owner has opened the entry's options, which create the address and token."""
    webhook_id = entry.data.get(CONF_PUSH_WEBHOOK_ID)
    if not webhook_id:
        return

    async def handle(hass: HomeAssistant, webhook_id: str, request: web.Request) -> web.Response:
        try:
            status, result = await _async_receive(hass, entry, request)
        except Exception as err:  # HA would log the secret address; the message may hold request data
            _LOGGER.error("Cookies from the extension were not taken: %s", type(err).__name__)
            status, result = HTTPStatus.INTERNAL_SERVER_ERROR, "error"
        return web.json_response({"result": result}, status=status)

    webhook.async_register(
        hass, DOMAIN, "AliExpress cookies", webhook_id, handle, local_only=False, allowed_methods=["POST"]
    )
    entry.async_on_unload(lambda: webhook.async_unregister(hass, webhook_id))


async def _async_receive(
    hass: HomeAssistant, entry: AliExpressOrdersConfigEntry, request: web.Request
) -> tuple[HTTPStatus, str]:
    authorization = request.headers.get("Authorization", "")
    if not _token_matches(entry, authorization):
        return HTTPStatus.UNAUTHORIZED, "unauthorized"

    raw = await _async_cookie(request)
    if raw is None:
        return HTTPStatus.BAD_REQUEST, "invalid_cookie"

    coordinator = entry.runtime_data
    now = dt_util.utcnow()
    if coordinator.state.paused_until is not None and now < coordinator.state.paused_until:
        return HTTPStatus.SERVICE_UNAVAILABLE, "captcha"
    if coordinator.last_push is not None and now - coordinator.last_push < PUSH_MIN_INTERVAL:
        return HTTPStatus.TOO_MANY_REQUESTS, "too_soon"
    coordinator.last_push = now

    info: AccountInfo | None = None
    try:
        info = await validate_cookie(hass, raw)
    except InvalidCookie:
        return HTTPStatus.BAD_REQUEST, "invalid_cookie"
    except AliAuthError:
        return HTTPStatus.UNPROCESSABLE_ENTITY, "invalid_auth"
    except AliCaptchaError:
        pass
    except AliError:
        return HTTPStatus.SERVICE_UNAVAILABLE, "cannot_connect"

    # The entry may have been reloaded or reconfigured while AliExpress was answering
    if entry.state is not ConfigEntryState.LOADED:
        return HTTPStatus.SERVICE_UNAVAILABLE, "reloading"
    if not _token_matches(entry, authorization):
        return HTTPStatus.UNAUTHORIZED, "unauthorized"
    coordinator = entry.runtime_data

    if info is None:
        coordinator.pause_for_captcha(dt_util.utcnow())
        await coordinator.async_save()
        return HTTPStatus.SERVICE_UNAVAILABLE, "captcha"
    if not _same_account(hass, entry, info.unique_id):
        return HTTPStatus.CONFLICT, "wrong_account"

    expired = coordinator.ali_state == "auth_failed" or any(entry.async_get_active_flows(hass, {SOURCE_REAUTH}))
    hass.config_entries.async_update_entry(
        entry, unique_id=entry.unique_id or info.unique_id, data={**entry.data, CONF_COOKIE: info.cookie}
    )
    coordinator.client.replace_cookies(parse_cookie_header(info.cookie))
    if expired:
        for flow in list(entry.async_get_active_flows(hass, {SOURCE_REAUTH})):
            hass.config_entries.flow.async_abort(flow["flow_id"])
        hass.config_entries.async_schedule_reload(entry.entry_id)
    return HTTPStatus.OK, "ok"


def _token_matches(entry: AliExpressOrdersConfigEntry, authorization: str) -> bool:
    expected = f"Bearer {entry.data[CONF_PUSH_TOKEN]}"
    return hmac.compare_digest(authorization.encode(), expected.encode())


def _same_account(hass: HomeAssistant, entry: AliExpressOrdersConfigEntry, account: str | None) -> bool:
    """An entry that does not know its account yet takes the first one that no other entry has."""
    if entry.unique_id:
        return account == entry.unique_id
    return account is None or hass.config_entries.async_entry_for_domain_unique_id(DOMAIN, account) is None


async def _async_cookie(request: web.Request) -> str | None:
    try:
        text = await request.text()
        if len(text) > PUSH_MAX_BYTES:
            return None
        cookie = json.loads(text)["cookie"]
    except (ValueError, KeyError, TypeError):
        return None
    return cookie if isinstance(cookie, str) and cookie else None
