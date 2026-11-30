"""Ukrposhta public tracking: parsing, status rules, not found and server errors."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from custom_components.aliexpress_orders.carriers.base import CarrierError
from custom_components.aliexpress_orders.carriers.ukrposhta import UP_BEARER, UkrposhtaTracker
from custom_components.aliexpress_orders.models import Carrier, ParcelStatus

from .helpers import load_json

URL = "https://www.ukrposhta.ua/status-tracking/0.0.1/statuses"
KYIV = ZoneInfo("Europe/Kyiv")


def _event(
    code: str, date: str, name: str = "Київ 1", country: str = "УКРАЇНА", text: str = "Подія"
) -> dict[str, Any]:
    return {
        "barcode": "RC900000001EE",
        "step": 1,
        "date": date,
        "index": "00000",
        "name": name,
        "event": code,
        "eventName": text,
        "country": country,
        "eventReason": None,
        "eventReason_id": 99,
        "mailType": 16,
        "indexOrder": 1,
        "value": None,
    }


async def _track(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, events: Any, number: str = "RC900000001EE"):
    aioclient_mock.get(URL, json=events)
    result = await UkrposhtaTracker(async_get_clientsession(hass)).track(number)
    method, url, _, headers = aioclient_mock.mock_calls[-1]
    assert url.query["barcode"] == number and url.query["lang"] == "uk"
    assert headers["Authorization"] == f"Bearer {UP_BEARER}"
    return result


async def test_ukrposhta_in_transit(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker) -> None:
    result = await _track(hass, aioclient_mock, load_json("ukrposhta_1.json"))
    assert result is not None
    assert result.carrier is Carrier.UKRPOSHTA and result.carrier_ref == "RC900000001EE"
    assert result.status is ParcelStatus.IN_TRANSIT
    assert [e.code for e in result.events] == ["17100", "27200", "77600"]
    assert result.events[0].time == datetime(2026, 11, 28, 10, 19, tzinfo=KYIV)
    assert result.events[0].text == "Відправлення прийняте"
    assert result.location == "Естонія"
    assert result.events[-1].location == "Естонія"
    assert result.eta is None


async def test_ukrposhta_delivered(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker) -> None:
    raw = load_json("ukrposhta_2.json")
    result = await _track(hass, aioclient_mock, raw, raw[0]["barcode"])
    assert result is not None and result.status is ParcelStatus.DELIVERED
    assert result.events[-1].code == "41000"
    assert result.location == raw[-1]["name"].strip()
    assert [e.time for e in result.events] == sorted(e.time for e in result.events)


async def test_events_sorted_even_if_answer_is_not(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker) -> None:
    events = [_event("21700", "2026-11-05T09:00:00"), _event("17100", "2026-11-01T09:00:00")]
    result = await _track(hass, aioclient_mock, events)
    assert [e.code for e in result.events] == ["17100", "21700"]
    assert result.status is ParcelStatus.AT_PICKUP_POINT


async def test_ukrposhta_redirect_31300_is_in_transit(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker) -> None:
    events = [_event("21700", "2026-11-05T09:00:00"), _event("31300", "2026-11-05T10:00:00")]
    result = await _track(hass, aioclient_mock, events)
    assert result.status is ParcelStatus.IN_TRANSIT


async def test_ukrposhta_return_leg(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker) -> None:
    events = [
        _event("21700", "2026-11-05T09:00:00"),
        _event("31200", "2026-11-20T09:00:00"),
        _event("20800", "2026-11-21T09:00:00"),
        _event("41000", "2026-12-01T09:00:00"),
    ]
    result = await _track(hass, aioclient_mock, events)
    assert result.status is ParcelStatus.RETURNING


async def test_ukrposhta_unknown_code_keeps_previous(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker) -> None:
    events = [_event("21700", "2026-11-05T09:00:00"), _event("99999", "2026-11-06T09:00:00")]
    assert (await _track(hass, aioclient_mock, events)).status is ParcelStatus.AT_PICKUP_POINT


async def test_ukrposhta_only_unknown_codes(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker) -> None:
    events = [_event("99999", "2026-11-06T09:00:00")]
    assert (await _track(hass, aioclient_mock, events)).status is ParcelStatus.UNKNOWN


async def test_ukrposhta_not_found(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker) -> None:
    aioclient_mock.get(URL, status=404, json=load_json("ukrposhta_not_found.json"))
    assert await UkrposhtaTracker(async_get_clientsession(hass)).track("RC123456785EE") is None


async def test_ukrposhta_empty_list_is_not_found(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker) -> None:
    aioclient_mock.get(URL, json=[])
    assert await UkrposhtaTracker(async_get_clientsession(hass)).track("RC123456785EE") is None


@pytest.mark.parametrize("kwargs", [{"status": 500, "text": "oops"}, {"exc": TimeoutError()}, {"json": {"x": 1}}])
async def test_server_error_raises(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, kwargs: dict) -> None:
    aioclient_mock.get(URL, **kwargs)
    with pytest.raises(CarrierError):
        await UkrposhtaTracker(async_get_clientsession(hass)).track("RC900000001EE")
