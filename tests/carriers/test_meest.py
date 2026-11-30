"""Meest tracking: the page salt and check, parsing, empty answers and errors."""

from __future__ import annotations

import hashlib
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from custom_components.aliexpress_orders.carriers.base import CarrierError
from custom_components.aliexpress_orders.carriers.meest import MeestTracker
from custom_components.aliexpress_orders.models import Carrier, ParcelStatus

from .helpers import load_bytes

NUMBER = "CV000000001US"
SALT = "0123456789abcdef0123456789abcdef"
PAGE = f"https://t.meest-group.com/n/{NUMBER}"
GET = "https://t.meest-group.com/get.php"


def _mock(aioclient_mock: AiohttpClientMocker, xml: bytes, page: str | None = None) -> None:
    aioclient_mock.get(PAGE, text=page if page is not None else f"<html><script>var salt = '{SALT}';</script></html>")
    aioclient_mock.post(GET, text=xml.decode())


async def test_meest_chk(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker) -> None:
    _mock(aioclient_mock, load_bytes("meest_1.xml"))
    await MeestTracker(async_get_clientsession(hass)).track(NUMBER)
    method, url, _, headers = aioclient_mock.mock_calls[-1]
    assert method.upper() == "POST"
    assert url.query["chk"] == hashlib.md5(f"{SALT}{NUMBER}{SALT}".encode()).hexdigest()
    assert url.query["number"] == NUMBER and url.query["lang"] == "uk" and url.query["what"] == "tracking"
    assert "application/xml" in headers["Accept"]


async def test_meest_parse(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker) -> None:
    _mock(aioclient_mock, load_bytes("meest_1.xml"))
    result = await MeestTracker(async_get_clientsession(hass)).track(NUMBER)
    assert result is not None and result.carrier is Carrier.MEEST and result.carrier_ref == NUMBER
    assert [e.code for e in result.events] == ["100", "606", "1200"]
    assert result.events[0].time == datetime(2026, 10, 1, 9, 0, tzinfo=ZoneInfo("Europe/Kyiv"))
    assert result.events[-1].text == "Відправлення прибуло у відділення"
    assert result.location == "Київ"
    assert result.status is ParcelStatus.AT_PICKUP_POINT
    assert result.eta is None


async def test_meest_empty_is_none(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker) -> None:
    _mock(aioclient_mock, load_bytes("meest_empty.xml"))
    assert await MeestTracker(async_get_clientsession(hass)).track(NUMBER) is None


async def test_meest_no_salt_raises(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker) -> None:
    _mock(aioclient_mock, load_bytes("meest_1.xml"), page="<html>changed</html>")
    with pytest.raises(CarrierError):
        await MeestTracker(async_get_clientsession(hass)).track(NUMBER)


async def test_meest_error_code_raises(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker) -> None:
    xml = load_bytes("meest_empty.xml").replace(b"<code>000</code>", b"<code>101</code>")
    _mock(aioclient_mock, xml)
    with pytest.raises(CarrierError):
        await MeestTracker(async_get_clientsession(hass)).track(NUMBER)


@pytest.mark.parametrize("kwargs", [{"status": 500, "text": "oops"}, {"exc": TimeoutError()}, {"text": "<not xml"}])
async def test_server_error_raises(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, kwargs: dict) -> None:
    aioclient_mock.get(PAGE, text=f"var salt = '{SALT}';")
    aioclient_mock.post(GET, **kwargs)
    with pytest.raises(CarrierError):
        await MeestTracker(async_get_clientsession(hass)).track(NUMBER)
