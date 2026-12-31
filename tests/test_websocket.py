"""The card's data feed: one subscription, every account, only visible parcels, pushed after each update."""

from __future__ import annotations

from datetime import timedelta

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util

from custom_components.aliexpress_orders.models import Carrier, ParcelStatus

from .test_sensor import NOW, PARCELS, parcel, setup_with_parcels


async def _subscribe(hass_ws_client, hass: HomeAssistant):
    client = await hass_ws_client(hass)
    await client.send_json_auto_id({"type": "aliexpress_orders/subscribe"})
    result = await client.receive_json()
    assert result["success"], result
    event = await client.receive_json()
    return client, result["id"], event["event"]


@pytest.mark.freeze_time(NOW)  # old parcels are hidden, then forgotten
async def test_subscribe_sends_and_updates(hass: HomeAssistant, hass_storage: dict, hass_ws_client) -> None:
    entry = await setup_with_parcels(hass, hass_storage)
    client, sub_id, view = await _subscribe(hass_ws_client, hass)
    assert view["accounts"] == [
        {"entry_id": entry.entry_id, "title": "AliExpress", "state": "ok", "last_sync": NOW.isoformat()}
    ]
    assert {p["id"] for p in view["parcels"]} == set(PARCELS)
    cable = next(p for p in view["parcels"] if p["id"] == "RK000000001LV")
    assert cable["title"] == "Кабель USB-C" and cable["status"] == "at_pickup_point" and cable["carrier"] == "ukrposhta"
    assert cable["location"] == "Київ 1" and cable["mail_no"] == "RK000000001LV" and cable["eta"] is None
    assert cable["items"] == [
        {
            "title": "Кабель USB-C",
            "image": None,
            "quantity": 1,
            "sku": None,
            "order_url": "https://www.aliexpress.com/p/order/detail.html?orderId=8000000000000001",
        }
    ]
    assert cable["history"] == [
        {"time": (NOW - timedelta(hours=3)).isoformat(), "source": "ukrposhta", "text": "Прибуло до Відділення"}
    ]

    coordinator = entry.runtime_data
    listeners = len(coordinator._listeners)
    coordinator.data["RK000000001LV"].status = ParcelStatus.DELIVERED
    coordinator.async_set_updated_data(coordinator.data)
    update = await client.receive_json()
    assert next(p for p in update["event"]["parcels"] if p["id"] == "RK000000001LV")["status"] == "delivered"

    await client.send_json_auto_id({"type": "unsubscribe_events", "subscription": sub_id})
    assert (await client.receive_json())["success"]
    assert len(coordinator._listeners) == listeners - 1


async def test_view_hides_old_delivered_and_merges_entries(
    hass: HomeAssistant, hass_storage: dict, hass_ws_client
) -> None:
    old = parcel(
        "RK000000009LV",
        ParcelStatus.DELIVERED,
        "Старе",
        Carrier.UKRPOSHTA,
        delivered_at=dt_util.utcnow() - timedelta(days=20),
    )
    await setup_with_parcels(hass, hass_storage, {"RK000000009LV": old}, unique_id="1111")
    await setup_with_parcels(hass, hass_storage, {"RK000000001LV": PARCELS["RK000000001LV"]}, unique_id="2222")
    _, _, view = await _subscribe(hass_ws_client, hass)
    assert len(view["accounts"]) == 2
    assert [p["id"] for p in view["parcels"]] == ["RK000000001LV"]
