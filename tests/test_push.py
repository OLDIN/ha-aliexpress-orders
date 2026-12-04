"""Cookies pushed by the browser extension: a secret webhook plus a bearer token."""

from __future__ import annotations

from datetime import timedelta
from unittest.mock import patch

import pytest
from homeassistant.config_entries import SOURCE_REAUTH
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.aliexpress_orders.aliexpress.mtop import AliApiError, AliAuthError, AliCaptchaError
from custom_components.aliexpress_orders.config_flow import AccountInfo
from custom_components.aliexpress_orders.const import DOMAIN
from custom_components.aliexpress_orders.diagnostics import async_get_config_entry_diagnostics

VALIDATE = "custom_components.aliexpress_orders.push.validate_cookie"
REFRESH = "custom_components.aliexpress_orders.coordinator.ParcelsCoordinator.async_refresh"
HOOK = "hook-secret-id"
TOKEN = "push-token-value"
URL = f"/api/webhook/{HOOK}"
AUTH = {"Authorization": f"Bearer {TOKEN}"}
BODY = {"cookie": "new=2"}


@pytest.fixture(autouse=True)
def no_refresh():
    with patch(REFRESH):
        yield


async def _setup(hass: HomeAssistant, **data: str) -> MockConfigEntry:
    assert await async_setup_component(hass, "webhook", {})
    entry = MockConfigEntry(
        domain=DOMAIN, unique_id="1234", data={"cookie": "old=1", "push_webhook_id": HOOK, "push_token": TOKEN, **data}
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


@pytest.fixture
def client(hass_client_no_auth):
    """The HTTP server freezes its routes when it starts: start it after the integration is set up."""

    class Lazy:
        _client = None

        async def post(self, *args, **kwargs):
            self._client = self._client or await hass_client_no_auth()
            return await self._client.post(*args, **kwargs)

    return Lazy()


def _valid(cookie: str = "new=2", account: str | None = "1234"):
    return patch(VALIDATE, return_value=AccountInfo(cookie, account))


async def test_live_session_takes_new_cookies_without_reload(hass: HomeAssistant, client) -> None:
    entry = await _setup(hass)
    coordinator = entry.runtime_data
    with _valid():
        response = await client.post(URL, json=BODY, headers=AUTH)
    assert response.status == 200 and await response.json() == {"result": "ok"}
    assert entry.data["cookie"] == "new=2" and entry.data["push_token"] == TOKEN
    assert entry.runtime_data is coordinator and coordinator.client.cookies == {"new": "2"}


async def test_expired_session_comes_back(hass: HomeAssistant, client) -> None:
    entry = await _setup(hass)
    expired = entry.runtime_data
    await expired._session_expired()
    await hass.async_block_till_done()
    assert list(entry.async_get_active_flows(hass, {SOURCE_REAUTH}))
    with _valid():
        response = await client.post(URL, json=BODY, headers=AUTH)
    await hass.async_block_till_done()
    assert response.status == 200
    assert entry.runtime_data is not expired and entry.runtime_data.ali_state == "ok"
    assert entry.runtime_data.client.cookies == {"new": "2"}
    assert not list(entry.async_get_active_flows(hass, {SOURCE_REAUTH}))


@pytest.mark.parametrize("headers", [{}, {"Authorization": "Bearer wrong"}, {"Authorization": TOKEN}])
async def test_wrong_token_is_refused_before_asking_aliexpress(hass: HomeAssistant, client, headers: dict) -> None:
    entry = await _setup(hass)
    with _valid() as validate:
        response = await client.post(URL, json=BODY, headers=headers)
    assert response.status == 401 and not validate.called
    assert entry.data["cookie"] == "old=1"


@pytest.mark.parametrize(
    "body", ["not json", "[1]", '{"cookie": 5}', '{"cookie": ""}', '{"cookie": "' + "a" * 70000 + '"}']
)
async def test_bad_body_is_refused(hass: HomeAssistant, client, body: str) -> None:
    await _setup(hass)
    with _valid() as validate:
        response = await client.post(URL, data=body, headers=AUTH)
    assert response.status == 400 and not validate.called


@pytest.mark.parametrize("account", ["9999", None])
async def test_another_or_unknown_account_is_refused(hass: HomeAssistant, client, account: str | None) -> None:
    entry = await _setup(hass)
    with _valid(account=account):
        response = await client.post(URL, json=BODY, headers=AUTH)
    assert response.status == 409 and await response.json() == {"result": "wrong_account"}
    assert entry.data["cookie"] == "old=1"


@pytest.mark.parametrize(
    ("error", "status", "result"),
    [
        (AliAuthError("expired"), 422, "invalid_auth"),
        (AliCaptchaError("captcha"), 503, "captcha"),
        (AliApiError("timeout"), 503, "cannot_connect"),
    ],
)
async def test_cookies_aliexpress_rejects_are_not_saved(
    hass: HomeAssistant, client, error: Exception, status: int, result: str
) -> None:
    entry = await _setup(hass)
    with patch(VALIDATE, side_effect=error):
        response = await client.post(URL, json=BODY, headers=AUTH)
    assert response.status == status and await response.json() == {"result": result}
    assert entry.data["cookie"] == "old=1"


async def test_one_check_a_minute(hass: HomeAssistant, client) -> None:
    await _setup(hass)
    with _valid() as validate:
        await client.post(URL, json=BODY, headers=AUTH)
        response = await client.post(URL, json=BODY, headers=AUTH)
    assert response.status == 429 and validate.call_count == 1


async def test_captcha_pause_is_respected(hass: HomeAssistant, client) -> None:
    entry = await _setup(hass)
    entry.runtime_data.state.paused_until = dt_util.utcnow() + timedelta(hours=1)
    with _valid() as validate:
        response = await client.post(URL, json=BODY, headers=AUTH)
    assert response.status == 503 and not validate.called


async def test_unload_removes_the_webhook(hass: HomeAssistant, client) -> None:
    entry = await _setup(hass)
    assert HOOK in hass.data["webhook"]
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert HOOK not in hass.data["webhook"]


async def test_options_create_the_address_and_token_once(hass: HomeAssistant, client) -> None:
    hass.config.external_url = "https://ha.example.org"
    entry = MockConfigEntry(domain=DOMAIN, unique_id="1234", data={"cookie": "old=1"})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    first = await hass.config_entries.options.async_init(entry.entry_id)
    await hass.async_block_till_done()
    shown = first["description_placeholders"]
    assert shown["url"] == f"https://ha.example.org/api/webhook/{entry.data['push_webhook_id']}"
    assert shown["token"] == entry.data["push_token"] and len(shown["token"]) >= 32
    assert entry.data["push_webhook_id"] in hass.data["webhook"]
    done = await hass.config_entries.options.async_configure(first["flow_id"], {"regenerate": False})
    assert done["type"] is FlowResultType.CREATE_ENTRY
    again = await hass.config_entries.options.async_init(entry.entry_id)
    assert again["description_placeholders"] == shown


async def test_options_regenerate_replaces_both(hass: HomeAssistant, client) -> None:
    hass.config.external_url = "https://ha.example.org"
    entry = await _setup(hass)
    form = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(form["flow_id"], {"regenerate": True})
    await hass.async_block_till_done()
    assert result["type"] is FlowResultType.FORM
    assert entry.data["push_webhook_id"] != HOOK and entry.data["push_token"] != TOKEN
    assert HOOK not in hass.data["webhook"] and entry.data["push_webhook_id"] in hass.data["webhook"]


async def test_diagnostics_hide_the_address_and_token(hass: HomeAssistant, client) -> None:
    entry = await _setup(hass)
    text = str(await async_get_config_entry_diagnostics(hass, entry))
    assert HOOK not in text and TOKEN not in text
