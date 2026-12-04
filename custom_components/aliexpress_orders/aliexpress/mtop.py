"""Async client for the AliExpress web API (mtop), signed the way the AliExpress pages sign it.

The session cookies come from the user's browser. They are sent as a Cookie header and never logged
or put into an exception message; cookies the server sets are kept so the session stays fresh.
"""

from __future__ import annotations

import hashlib
import json
import time
from collections.abc import Callable
from datetime import datetime
from typing import Any, Literal

import aiohttp

from ..const import MTOP_BASE, USER_AGENT

_TOKEN_COOKIE = "_m_h5_tk"
_TOKEN_RETRY = ("TOKEN_EMPTY", "TOKEN_EXOIRED", "TOKEN_EXPIRED")
_TIMEOUT = aiohttp.ClientTimeout(total=20)


class AliError(Exception):
    """Any failure of an AliExpress call."""


class AliAuthError(AliError):
    """The session is gone: the user has to paste fresh cookies."""


class AliCaptchaError(AliError):
    """AliExpress anti-bot asks for a captcha."""


class AliApiError(AliError):
    """Network trouble or an unexpected answer."""


def parse_cookie_header(raw: str) -> dict[str, str]:
    """Cookies from the value of a `cookie` request header, however it was copied."""
    text = raw.strip().strip("\"'")
    if text.lower().startswith("cookie:"):
        text = text.split(":", 1)[1]
    jar: dict[str, str] = {}
    for part in text.replace("\n", ";").replace("\r", ";").split(";"):
        part = part.strip().strip("\"'")
        if "=" in part:
            name, value = part.split("=", 1)
            if name.strip():
                jar[name.strip()] = value.strip()
    return jar


def format_cookie_header(jar: dict[str, str]) -> str:
    return "; ".join(f"{name}={value}" for name, value in jar.items())


def cookie_field(jar: dict[str, str], cookie: str, key: str) -> str | None:
    """A field of a cookie shaped like `a=1&b=2` (the page's getCookie(cookie, key))."""
    for pair in jar.get(cookie, "").split("&"):
        if pair.startswith(key + "="):
            return pair.split("=", 1)[1]
    return None


def gmt_offsets(now: datetime) -> tuple[str, str]:
    """The time zone as the order list ("GMT+0200") and the tracking page ("GMT+02:00") send it."""
    offset = now.strftime("%z")  # +0200
    return f"GMT{offset}", f"GMT{offset[:3]}:{offset[3:]}"


class MtopClient:
    """Calls mtop APIs with the user's cookies and keeps the cookies the server refreshes."""

    def __init__(
        self,
        session: aiohttp.ClientSession,
        cookies: dict[str, str],
        on_cookies: Callable[[dict[str, str]], None] | None = None,
    ) -> None:
        self._session = session
        self._jar = dict(cookies)
        self._generation = 0  # grows when the cookies are replaced from outside
        self.on_cookies = on_cookies  # set after construction when the owner is created later

    @property
    def cookies(self) -> dict[str, str]:
        return dict(self._jar)

    def replace_cookies(self, cookies: dict[str, str]) -> None:
        """A fresh session from outside: nothing of the old one is kept."""
        self._jar = dict(cookies)
        self._generation += 1

    async def call(
        self,
        api: str,
        data: dict[str, Any],
        *,
        app_key: str,
        referer: str,
        method: Literal["GET", "POST"] = "GET",
        extra_params: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        """Call `api` and return the response's `data` object (`extra_params` go to the query string)."""
        before = dict(self._jar)
        try:
            return await self._call_with_token_retry(api, data, app_key, referer, method, extra_params or {})
        finally:
            if self._jar != before and self.on_cookies is not None:
                self.on_cookies(dict(self._jar))

    async def _call_with_token_retry(
        self, api: str, data: dict[str, Any], app_key: str, referer: str, method: str, extra: dict[str, str]
    ) -> dict[str, Any]:
        payload = json.dumps(data, separators=(",", ":"), ensure_ascii=False)
        ret = ""
        generation = self._generation
        for _ in range(2):  # the second time with the token the server has just set
            body = await self._request(api, payload, app_key, referer, method, extra)
            ret = " ".join(body.get("ret") or [])
            succeeded = any(item.startswith("SUCCESS") for item in body.get("ret") or [])
            if not succeeded and generation != self._generation:
                # The complaint is about cookies that are gone: it says nothing about the new ones
                raise AliApiError(f"{api}: cookies were replaced during the call")
            if any(marker in ret for marker in _TOKEN_RETRY):
                continue
            if succeeded:
                result = body.get("data")
                return result if isinstance(result, dict) else {}
            raise _classify(ret)
        raise AliApiError(f"token was not accepted: {_code(ret)}")

    async def _request(
        self, api: str, payload: str, app_key: str, referer: str, method: str, extra: dict[str, str]
    ) -> dict[str, Any]:
        generation = self._generation
        token = self._jar.get(_TOKEN_COOKIE, "").split("_")[0]
        t = str(int(time.time() * 1000))
        params = {
            "jsv": "2.5.1",
            "appKey": app_key,
            "t": t,
            "sign": hashlib.md5(f"{token}&{t}&{app_key}&{payload}".encode()).hexdigest(),
            "api": api,
            "v": "1.0",
            "timeout": "15000",
            "type": "originaljson",
            "dataType": "json",
            **extra,
        }
        headers = {
            "User-Agent": USER_AGENT,
            "Referer": referer,
            "Accept": "application/json",
            "Cookie": format_cookie_header(self._jar),
        }
        url = MTOP_BASE.format(api=api)
        try:
            if method == "POST":
                response = await self._session.post(
                    url, params=params, data={"data": payload}, headers=headers, timeout=_TIMEOUT
                )
            else:
                response = await self._session.get(
                    url, params={**params, "data": payload}, headers=headers, timeout=_TIMEOUT
                )
            async with response:
                if generation == self._generation:  # never mix an old answer into new cookies
                    for name, morsel in response.cookies.items():
                        self._jar[name] = morsel.value
                text = await response.text()
        except (aiohttp.ClientError, TimeoutError) as err:
            raise AliApiError(f"{api}: {type(err).__name__}") from None
        try:
            body = json.loads(text)
        except ValueError:
            raise AliApiError(f"{api}: HTTP {response.status}, not JSON") from None
        return body if isinstance(body, dict) else {}


def _code(ret: str) -> str:
    """The error code without the message (the message may echo request details)."""
    return ret.split("::", 1)[0] or "empty answer"


def _classify(ret: str) -> AliError:
    if "SESSION_EXPIRED" in ret or "LOGIN" in ret.upper():
        return AliAuthError(_code(ret))
    if "RGV587" in ret or "USER_VALIDATE" in ret:
        return AliCaptchaError(_code(ret))
    return AliApiError(_code(ret))
