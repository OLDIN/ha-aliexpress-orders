"""The mtop client: signing, token refresh, error classes. All cookie values here are invented."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timedelta, timezone
from typing import Any

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker, AiohttpClientMockResponse
from yarl import URL

from custom_components.aliexpress_orders.aliexpress.mtop import (
    AliApiError,
    AliAuthError,
    AliCaptchaError,
    MtopClient,
    cookie_field,
    format_cookie_header,
    gmt_offsets,
    parse_cookie_header,
)

API = "mtop.aliexpress.trade.buyer.order.list"
URL_BASE = f"https://acs.aliexpress.com/h5/{API}/1.0/"
JAR = {"a": "1", "_m_h5_tk": "abc_1"}


def _queue(aioclient_mock: AiohttpClientMocker, method: str, *replies: dict[str, Any]) -> None:
    """Answer successive requests to the API with the given replies (json, cookies, text)."""
    pending = list(replies)

    async def side_effect(m: str, url: URL, data: Any) -> AiohttpClientMockResponse:
        reply = pending.pop(0)
        return AiohttpClientMockResponse(
            m, url, json=reply.get("json"), text=reply.get("text"), cookies=reply.get("cookies")
        )

    getattr(aioclient_mock, method)(URL_BASE, side_effect=side_effect)


def _ok(data: dict[str, Any] | None = None) -> dict[str, Any]:
    return {"json": {"api": API, "ret": ["SUCCESS::调用成功"], "data": data or {"x": 1}}}


def test_parse_cookie_header_shapes() -> None:
    for raw in [
        "cookie: a=1; _m_h5_tk=abc_1",
        '"a=1; _m_h5_tk=abc_1;"',
        "a=1;\n _m_h5_tk=abc_1\n",
        "Cookie:a=1;_m_h5_tk=abc_1",
    ]:
        assert parse_cookie_header(raw) == {"a": "1", "_m_h5_tk": "abc_1"}


def test_parse_cookie_header_keeps_equals_in_value_and_drops_junk() -> None:
    assert parse_cookie_header("x=a=b; junk; ;y=") == {"x": "a=b", "y": ""}


def test_format_cookie_header_roundtrip() -> None:
    assert parse_cookie_header(format_cookie_header(JAR)) == JAR


def test_cookie_field() -> None:
    jar = {"aep_usuc_f": "site=glo&c_tp=USD&region=UA&b_locale=en_US"}
    assert cookie_field(jar, "aep_usuc_f", "region") == "UA"
    assert cookie_field(jar, "aep_usuc_f", "b_locale") == "en_US"
    assert cookie_field(jar, "aep_usuc_f", "missing") is None
    assert cookie_field({}, "aep_usuc_f", "region") is None


def test_gmt_offsets() -> None:
    assert gmt_offsets(datetime(2026, 11, 30, 12, tzinfo=timezone(timedelta(hours=2)))) == ("GMT+0200", "GMT+02:00")
    assert gmt_offsets(datetime(2026, 7, 1, 12, tzinfo=timezone(timedelta(hours=3)))) == ("GMT+0300", "GMT+03:00")
    assert gmt_offsets(datetime(2026, 7, 1, 12, tzinfo=timezone(timedelta(hours=-5, minutes=-30)))) == (
        "GMT-0530",
        "GMT-05:30",
    )


async def test_sign_matches_md5(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker) -> None:
    _queue(aioclient_mock, "get", _ok({"orders": []}))
    client = MtopClient(async_get_clientsession(hass), dict(JAR))
    data = {"statusTab": None, "_lang": "uk_UA", "text": "ї"}
    result = await client.call(API, data, app_key="24815441", referer="https://www.aliexpress.com/p/order/index.html")
    assert result == {"orders": []}
    method, url, _, headers = aioclient_mock.mock_calls[0]
    q = url.query
    payload = json.dumps(data, separators=(",", ":"), ensure_ascii=False)
    assert q["data"] == payload
    assert q["sign"] == hashlib.md5(f"abc&{q['t']}&24815441&{payload}".encode()).hexdigest()
    assert (q["jsv"], q["appKey"], q["api"], q["v"], q["type"], q["dataType"]) == (
        "2.5.1",
        "24815441",
        API,
        "1.0",
        "originaljson",
        "json",
    )
    assert headers["Cookie"] == "a=1; _m_h5_tk=abc_1"
    assert headers["Referer"] == "https://www.aliexpress.com/p/order/index.html"
    assert "Chrome/" in headers["User-Agent"]


async def test_token_refresh_retries_once_and_reports_cookies(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    seen: list[dict[str, str]] = []
    _queue(
        aioclient_mock,
        "get",
        {"json": {"ret": ["FAIL_SYS_TOKEN_EXOIRED::令牌过期"], "data": {}}, "cookies": {"_m_h5_tk": "new_2"}},
        _ok(),
    )
    client = MtopClient(async_get_clientsession(hass), dict(JAR), on_cookies=seen.append)
    assert await client.call(API, {}, app_key="24815441", referer="r") == {"x": 1}
    assert len(aioclient_mock.mock_calls) == 2
    second = aioclient_mock.mock_calls[1][1].query
    assert second["sign"] == hashlib.md5(f"new&{second['t']}&24815441&{{}}".encode()).hexdigest()
    assert len(seen) == 1 and seen[0]["_m_h5_tk"] == "new_2"
    assert client.cookies["_m_h5_tk"] == "new_2"


async def test_unchanged_cookies_are_not_reported(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker) -> None:
    seen: list[dict[str, str]] = []
    _queue(aioclient_mock, "get", {**_ok(), "cookies": {"_m_h5_tk": "abc_1"}})
    client = MtopClient(async_get_clientsession(hass), dict(JAR), on_cookies=seen.append)
    await client.call(API, {}, app_key="24815441", referer="r")
    assert seen == []


@pytest.mark.parametrize(
    ("ret", "error"),
    [
        ("FAIL_SYS_SESSION_EXPIRED::Session过期", AliAuthError),
        ("FAIL_SYS_LOGIN_REQUIRED::need login", AliAuthError),
        ("RGV587_ERROR::SM::哎哟喂,被挤爆啦", AliCaptchaError),
        ("FAIL_SYS_USER_VALIDATE::验证", AliCaptchaError),
        ("FAIL_BIZ_X::oops", AliApiError),
    ],
)
async def test_error_classes(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, ret: str, error: type) -> None:
    _queue(aioclient_mock, "get", {"json": {"ret": [ret], "data": {}}})
    client = MtopClient(async_get_clientsession(hass), dict(JAR))
    with pytest.raises(error) as caught:
        await client.call(API, {}, app_key="24815441", referer="r")
    assert "abc_1" not in str(caught.value)


async def test_non_json_is_api_error(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker) -> None:
    _queue(aioclient_mock, "get", {"text": "<html>blocked</html>"})
    client = MtopClient(async_get_clientsession(hass), dict(JAR))
    with pytest.raises(AliApiError):
        await client.call(API, {}, app_key="24815441", referer="r")


async def test_token_retry_gives_up_after_second_failure(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    expired = {"json": {"ret": ["FAIL_SYS_TOKEN_EMPTY::令牌为空"], "data": {}}}
    _queue(aioclient_mock, "get", expired, expired)
    client = MtopClient(async_get_clientsession(hass), dict(JAR))
    with pytest.raises(AliApiError):
        await client.call(API, {}, app_key="24815441", referer="r")
    assert len(aioclient_mock.mock_calls) == 2


async def test_post_sends_data_in_body(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker) -> None:
    _queue(aioclient_mock, "post", _ok())
    client = MtopClient(async_get_clientsession(hass), dict(JAR))
    await client.call(API, {"pageIndex": 2}, app_key="24815441", referer="r", method="POST")
    method, url, data, _ = aioclient_mock.mock_calls[0]
    assert method.upper() == "POST"
    assert "data" not in url.query and "sign" in url.query
    assert data == {"data": '{"pageIndex":2}'}


async def test_network_error_is_api_error(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker) -> None:
    aioclient_mock.get(URL_BASE, exc=TimeoutError())
    client = MtopClient(async_get_clientsession(hass), dict(JAR))
    with pytest.raises(AliApiError):
        await client.call(API, {}, app_key="24815441", referer="r")


async def test_extra_params_go_to_the_query(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker) -> None:
    _queue(aioclient_mock, "post", _ok())
    client = MtopClient(async_get_clientsession(hass), dict(JAR))
    extra = {"post": "1", "isSec": "1", "needLogin": "true", "ecode": "1"}
    await client.call(API, {"params": "{}"}, app_key="24815441", referer="r", method="POST", extra_params=extra)
    query = aioclient_mock.mock_calls[0][1].query
    assert {k: query[k] for k in extra} == extra


@pytest.mark.parametrize("ret", ["FAIL_SYS_SESSION_EXPIRED::x", "FAIL_SYS_TOKEN_EXPIRED::x", "RGV587_ERROR::x"])
async def test_answer_to_replaced_cookies_changes_nothing(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, ret: str
) -> None:
    saved: list[dict[str, str]] = []
    client = MtopClient(async_get_clientsession(hass), dict(JAR), on_cookies=saved.append)

    async def side_effect(m: str, url: URL, data: Any) -> AiohttpClientMockResponse:
        client.replace_cookies({"new": "2"})  # arrives while the old request is on its way
        return AiohttpClientMockResponse(m, url, json={"ret": [ret]}, cookies={"old": "x"})

    aioclient_mock.get(URL_BASE, side_effect=side_effect)
    with pytest.raises(AliApiError):  # neither an expired session nor a captcha of the new one
        await client.call(API, {}, app_key="1", referer="r")
    assert client.cookies == {"new": "2"}
    assert all(jar == {"new": "2"} for jar in saved)
    assert aioclient_mock.call_count == 1
