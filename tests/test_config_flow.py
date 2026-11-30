"""Config flow: paste the cookie header, re-paste it when the session expires."""

from __future__ import annotations

import copy
import json
from pathlib import Path
from unittest.mock import patch

import pytest
from homeassistant import config_entries
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from custom_components.aliexpress_orders.aliexpress.mtop import AliApiError, AliAuthError, AliCaptchaError
from custom_components.aliexpress_orders.config_flow import AccountInfo, InvalidCookie, validate_cookie
from custom_components.aliexpress_orders.const import DOMAIN

COOKIE = "cookie: a=1; _m_h5_tk=abc_1"
VALIDATE = "custom_components.aliexpress_orders.config_flow.validate_cookie"
SETUP = "custom_components.aliexpress_orders.async_setup_entry"
LIST_URL = "https://acs.aliexpress.com/h5/mtop.aliexpress.trade.buyer.order.list/1.0/"


def _page(suffixes: tuple[str, ...]) -> dict:
    page = json.loads((Path(__file__).parent / "fixtures" / "aliexpress" / "order_list_init.json").read_text())
    blocks = {k: v for k, v in page["data"].items() if not k.startswith("pc_om_list_order_")}
    template = next(v for k, v in page["data"].items() if k.startswith("pc_om_list_order_"))
    for n, suffix in enumerate(suffixes):
        order = copy.deepcopy(template)
        order["fields"]["orderId"] = f"80000000000{n}{suffix}"
        blocks[f"pc_om_list_order_80000000000{n}{suffix}"] = order
    page["data"] = blocks
    return page


async def test_validate_cookie_reads_account(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker) -> None:
    aioclient_mock.get(
        LIST_URL, json={"ret": ["SUCCESS::ok"], "data": _page(("1234", "1234"))}, cookies={"_m_h5_tk": "fresh_2"}
    )
    info = await validate_cookie(hass, COOKIE)
    assert info == AccountInfo(cookie="a=1; _m_h5_tk=fresh_2", unique_id="1234")


async def test_validate_cookie_mixed_suffixes_has_no_unique_id(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    aioclient_mock.get(LIST_URL, json={"ret": ["SUCCESS::ok"], "data": _page(("1234", "5678"))})
    assert (await validate_cookie(hass, COOKIE)).unique_id is None


async def test_validate_cookie_rejects_garbage(hass: HomeAssistant) -> None:
    with pytest.raises(InvalidCookie):
        await validate_cookie(hass, "  just some text ")


async def test_user_flow_creates_entry(hass: HomeAssistant) -> None:
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    assert result["type"] is FlowResultType.FORM and result["step_id"] == "user"
    with patch(VALIDATE, return_value=AccountInfo("a=1; _m_h5_tk=abc_1", "1234")), patch(SETUP, return_value=True):
        result = await hass.config_entries.flow.async_configure(result["flow_id"], {"cookie": COOKIE})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "AliExpress" and result["data"] == {"cookie": "a=1; _m_h5_tk=abc_1"}
    assert result["result"].unique_id == "1234"


@pytest.mark.parametrize(
    ("error", "key"),
    [
        (InvalidCookie(), "invalid_cookie"),
        (AliAuthError("FAIL_SYS_SESSION_EXPIRED"), "invalid_auth"),
        (AliCaptchaError("RGV587_ERROR"), "captcha"),
        (AliApiError("timeout"), "cannot_connect"),
    ],
)
async def test_user_flow_errors(hass: HomeAssistant, error: Exception, key: str) -> None:
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    with patch(VALIDATE, side_effect=error):
        result = await hass.config_entries.flow.async_configure(result["flow_id"], {"cookie": COOKIE})
    assert result["type"] is FlowResultType.FORM and result["errors"] == {"base": key}


async def test_duplicate_account_aborts(hass: HomeAssistant) -> None:
    MockConfigEntry(domain=DOMAIN, unique_id="1234", data={"cookie": "x=1"}).add_to_hass(hass)
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    with patch(VALIDATE, return_value=AccountInfo("a=1", "1234")):
        result = await hass.config_entries.flow.async_configure(result["flow_id"], {"cookie": COOKIE})
    assert result["type"] is FlowResultType.ABORT and result["reason"] == "already_configured"


async def test_reauth_updates_cookie_and_reloads(hass: HomeAssistant) -> None:
    entry = MockConfigEntry(domain=DOMAIN, unique_id="1234", data={"cookie": "old=1"})
    entry.add_to_hass(hass)
    result = await entry.start_reauth_flow(hass)
    assert result["step_id"] == "reauth_confirm"
    with patch(VALIDATE, return_value=AccountInfo("new=2", "1234")), patch(SETUP, return_value=True) as setup:
        result = await hass.config_entries.flow.async_configure(result["flow_id"], {"cookie": "new=2"})
        await hass.async_block_till_done()
    assert result["type"] is FlowResultType.ABORT and result["reason"] == "reauth_successful"
    assert entry.data == {"cookie": "new=2"} and setup.called


async def test_reauth_with_another_account_is_refused(hass: HomeAssistant) -> None:
    entry = MockConfigEntry(domain=DOMAIN, unique_id="1234", data={"cookie": "old=1"})
    entry.add_to_hass(hass)
    result = await entry.start_reauth_flow(hass)
    with patch(VALIDATE, return_value=AccountInfo("new=2", "9999")):
        result = await hass.config_entries.flow.async_configure(result["flow_id"], {"cookie": "new=2"})
    assert result["type"] is FlowResultType.FORM and result["errors"] == {"base": "wrong_account"}
    assert entry.data == {"cookie": "old=1"}
