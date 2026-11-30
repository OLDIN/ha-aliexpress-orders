"""Nova Poshta site tracking: parsing, status rules, not found and server errors."""

from __future__ import annotations

import copy
from datetime import UTC, datetime

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from custom_components.aliexpress_orders.carriers.base import CarrierError
from custom_components.aliexpress_orders.carriers.novaposhta import NovaPoshtaTracker
from custom_components.aliexpress_orders.models import Carrier, ParcelStatus

from .helpers import load_json

NUMBER = "AENM0000000003"
URL = f"https://api.novaposhta.ua/site/v.1.0/shipments/tracking/{NUMBER}"


async def _track(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, body: dict):
    aioclient_mock.get(URL, json=body)
    result = await NovaPoshtaTracker(async_get_clientsession(hass)).track(NUMBER)
    assert aioclient_mock.mock_calls[-1][3]["Accept-Language"] == "uk"
    return result


async def test_novaposhta_received(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker) -> None:
    raw = load_json("novaposhta_1.json")
    result = await _track(hass, aioclient_mock, raw)
    assert result is not None and result.carrier is Carrier.NOVAPOSHTA
    assert result.carrier_ref == raw["number"]
    assert result.status is ParcelStatus.DELIVERED
    assert result.eta == datetime(2026, 11, 3, 19, 0, tzinfo=UTC)
    assert result.events[0].time == datetime(2026, 10, 27, 22, 30, 40, tzinfo=UTC)
    assert result.events[0].code == "80" and result.events[0].text == raw["tracking"][0]["event_name"]
    assert [e.time for e in result.events] == sorted(e.time for e in result.events)
    assert result.location == "поштомат 1, Київ"


async def test_novaposhta_at_locker(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker) -> None:
    raw = copy.deepcopy(load_json("novaposhta_1.json"))
    raw["tracking"] = raw["tracking"][:-1]  # before the parcel was taken out of the locker
    result = await _track(hass, aioclient_mock, raw)
    assert result.status is ParcelStatus.AT_PICKUP_POINT
    assert result.location == "поштомат 1, Київ"


async def test_novaposhta_flight_codes(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker) -> None:
    raw = copy.deepcopy(load_json("novaposhta_1.json"))
    raw["tracking"] = raw["tracking"][:1]  # only «dispatched from the airport» (code 80)
    result = await _track(hass, aioclient_mock, raw)
    assert result.status is ParcelStatus.IN_TRANSIT
    assert result.location == "HONG KONG"


async def test_novaposhta_redirect_is_in_transit(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker) -> None:
    raw = copy.deepcopy(load_json("novaposhta_1.json"))
    cut = next(i for i, e in enumerate(raw["tracking"]) if e["code"] == "104")
    raw["tracking"] = raw["tracking"][: cut + 1]
    assert (await _track(hass, aioclient_mock, raw)).status is ParcelStatus.IN_TRANSIT


async def test_novaposhta_not_found(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker) -> None:
    aioclient_mock.get(URL, status=404, json=load_json("novaposhta_not_found.json"))
    assert await NovaPoshtaTracker(async_get_clientsession(hass)).track(NUMBER) is None


async def test_novaposhta_no_events_is_not_found(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker) -> None:
    raw = copy.deepcopy(load_json("novaposhta_1.json"))
    raw["tracking"] = []
    assert await _track(hass, aioclient_mock, raw) is None


@pytest.mark.parametrize("kwargs", [{"status": 500, "text": "oops"}, {"exc": TimeoutError()}, {"json": ["x"]}])
async def test_server_error_raises(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, kwargs: dict) -> None:
    aioclient_mock.get(URL, **kwargs)
    with pytest.raises(CarrierError):
        await NovaPoshtaTracker(async_get_clientsession(hass)).track(NUMBER)
