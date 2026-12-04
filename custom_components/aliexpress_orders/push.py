"""Cookies pushed by the browser extension.

The channel can only replace the cookies of its own account: a secret webhook address plus a bearer token,
and AliExpress must confirm the cookies belong to the same buyer. Nothing can be read through it.
"""

from __future__ import annotations

import hmac
import json
from http import HTTPStatus
from typing import TYPE_CHECKING

from aiohttp import web
from homeassistant.components import webhook
from homeassistant.config_entries import SOURCE_REAUTH
from homeassistant.core import HomeAssistant, callback
from homeassistant.util import dt as dt_util

from .aliexpress.mtop import AliAuthError, AliCaptchaError, AliError, parse_cookie_header
from .config_flow import InvalidCookie, validate_cookie
from .const import CONF_COOKIE, CONF_PUSH_TOKEN, CONF_PUSH_WEBHOOK_ID, DOMAIN, PUSH_MAX_BYTES, PUSH_MIN_INTERVAL

if TYPE_CHECKING:
    from . import AliExpressOrdersConfigEntry


@callback
def async_register_push(hass: HomeAssistant, entry: AliExpressOrdersConfigEntry) -> None:
    """Nothing listens until the owner has opened the entry's options, which create the address and token."""
    webhook_id = entry.data.get(CONF_PUSH_WEBHOOK_ID)
    if not webhook_id:
        return

    async def handle(hass: HomeAssistant, webhook_id: str, request: web.Request) -> web.Response:
        status, result = await _async_receive(hass, entry, request)
        return web.json_response({"result": result}, status=status)

    webhook.async_register(
        hass, DOMAIN, "AliExpress cookies", webhook_id, handle, local_only=False, allowed_methods=["POST"]
    )
    entry.async_on_unload(lambda: webhook.async_unregister(hass, webhook_id))


async def _async_receive(
    hass: HomeAssistant, entry: AliExpressOrdersConfigEntry, request: web.Request
) -> tuple[HTTPStatus, str]:
    expected = f"Bearer {entry.data[CONF_PUSH_TOKEN]}"
    if not hmac.compare_digest(request.headers.get("Authorization", "").encode(), expected.encode()):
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

    try:
        info = await validate_cookie(hass, raw)
    except InvalidCookie:
        return HTTPStatus.BAD_REQUEST, "invalid_cookie"
    except AliAuthError:
        return HTTPStatus.UNPROCESSABLE_ENTITY, "invalid_auth"
    except AliCaptchaError:
        return HTTPStatus.SERVICE_UNAVAILABLE, "captcha"
    except AliError:
        return HTTPStatus.SERVICE_UNAVAILABLE, "cannot_connect"
    if entry.unique_id and info.unique_id != entry.unique_id:
        return HTTPStatus.CONFLICT, "wrong_account"

    hass.config_entries.async_update_entry(entry, data={**entry.data, CONF_COOKIE: info.cookie})
    if coordinator.ali_state == "auth_failed":
        for flow in list(entry.async_get_active_flows(hass, {SOURCE_REAUTH})):
            hass.config_entries.flow.async_abort(flow["flow_id"])
        hass.config_entries.async_schedule_reload(entry.entry_id)
    else:
        coordinator.client.replace_cookies(parse_cookie_header(info.cookie))
    return HTTPStatus.OK, "ok"


async def _async_cookie(request: web.Request) -> str | None:
    try:
        text = await request.text()
        if len(text) > PUSH_MAX_BYTES:
            return None
        cookie = json.loads(text)["cookie"]
    except (ValueError, KeyError, TypeError):
        return None
    return cookie if isinstance(cookie, str) and cookie else None
