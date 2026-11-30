"""Sensors, the refresh service and redacted diagnostics."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from typing import Any
from unittest.mock import AsyncMock, patch

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.aliexpress_orders import coordinator as coordinator_module
from custom_components.aliexpress_orders.const import DOMAIN
from custom_components.aliexpress_orders.coordinator import ParcelsCoordinator
from custom_components.aliexpress_orders.diagnostics import async_get_config_entry_diagnostics
from custom_components.aliexpress_orders.models import Carrier, HistoryEvent, Item, Parcel, ParcelStatus
from custom_components.aliexpress_orders.store import StoredState

from .coordinator_helpers import FakeClient, make_coordinator

NOW = datetime(2026, 11, 30, 10, 0, tzinfo=UTC)
COOKIE = "a=1; _m_h5_tk=fakesecret42_1"  # hygiene: allow (a fake value)


def parcel(pid: str, status: ParcelStatus, title: str, carrier: Carrier = Carrier.UKRPOSHTA, **extra: Any) -> Parcel:
    return Parcel(
        id=pid,
        items=[Item("8000000000000001", "8000000000000101", title, None, 1, None, "Store 1")],
        orders=["8000000000000001"],
        mail_no=None if pid.startswith("order:") else pid,
        origin_mail_no=None,
        shipping_method=None,
        carrier=carrier,
        carrier_ref=None if pid.startswith("order:") else pid,
        carrier_since=None,
        status=status,
        status_text="Прибуло до Відділення",
        location=extra.get("location"),
        eta=None,
        history=[HistoryEvent(NOW - timedelta(hours=3), carrier.value, "21700", "Прибуло до Відділення")],
        delivered_at=extra.get("delivered_at"),
        created_at=NOW - timedelta(days=5),
        updated_at=NOW,
    )


PARCELS = {
    "RK000000001LV": parcel("RK000000001LV", ParcelStatus.AT_PICKUP_POINT, "Кабель USB-C", location="Київ 1"),
    "RC000000002EE": parcel("RC000000002EE", ParcelStatus.IN_TRANSIT, "Паяльник T12", Carrier.ALIEXPRESS),
    "RK000000003LV": parcel("RK000000003LV", ParcelStatus.PROBLEM, "Лампа"),
    "AENM0000000003": parcel("AENM0000000003", ParcelStatus.DELIVERED, "Чохол", Carrier.NOVAPOSHTA, delivered_at=NOW),
    "order:8000000000000005": parcel(
        "order:8000000000000005", ParcelStatus.AWAITING_SHIPMENT, "Фільтр", Carrier.ALIEXPRESS
    ),
}


async def setup_with_parcels(
    hass: HomeAssistant, hass_storage: dict, parcels: dict[str, Parcel] | None = None, unique_id: str = "1234"
) -> MockConfigEntry:
    entry = MockConfigEntry(domain=DOMAIN, unique_id=unique_id, data={"cookie": COOKIE}, title="AliExpress")
    entry.add_to_hass(hass)
    state = StoredState(parcels=PARCELS if parcels is None else parcels, initialized=True, last_ali_sync=NOW)
    hass_storage[f"{DOMAIN}.{entry.entry_id}"] = {
        "version": 1,
        "minor_version": 1,
        "key": f"{DOMAIN}.{entry.entry_id}",
        "data": state.to_dict(),
    }

    async def unchanged(self: ParcelsCoordinator) -> dict:
        return self.state.parcels

    with patch.object(ParcelsCoordinator, "_async_update_data", unchanged):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
    return entry


async def test_sensors(hass: HomeAssistant, hass_storage: dict) -> None:
    await setup_with_parcels(hass, hass_storage)
    assert hass.states.get("sensor.aliexpress_orders_in_transit").state == "2"
    pickup = hass.states.get("sensor.aliexpress_orders_awaiting_pickup")
    assert pickup.state == "1"
    assert pickup.attributes["parcels"] == [
        {
            "title": "Кабель USB-C",
            "carrier": "ukrposhta",
            "location": "Київ 1",
            "since": (NOW - timedelta(hours=3)).isoformat(),
        }
    ]
    assert hass.states.get("sensor.aliexpress_orders_awaiting_shipment").state == "1"
    assert hass.states.get("sensor.aliexpress_orders_last_sync").state == NOW.isoformat()


async def test_refresh_service_calls_every_account(hass: HomeAssistant, hass_storage: dict) -> None:
    entry = await setup_with_parcels(hass, hass_storage)
    with patch.object(ParcelsCoordinator, "async_force_refresh", AsyncMock()) as force:
        await hass.services.async_call(DOMAIN, "refresh", {}, blocking=True)
    assert force.await_count == 1
    assert entry.runtime_data is not None


async def test_refresh_rate_limited(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def pause(seconds: float) -> None:
        return None

    monkeypatch.setattr(coordinator_module, "_pause", pause)
    await hass.config.async_set_time_zone("Europe/Kyiv")
    freezer.move_to(NOW)
    client = FakeClient()
    tracker = AsyncMock()
    tracker.carrier = Carrier.UKRPOSHTA
    tracker.track.return_value = None
    coordinator, _ = await make_coordinator(hass, client, {Carrier.UKRPOSHTA: tracker})
    await coordinator.async_force_refresh()
    assert len(client.list_calls()) == 2 and tracker.track.await_count == 1
    freezer.move_to(NOW + timedelta(minutes=5))
    coordinator.data["RC000000002EE"].probe_now = True
    await coordinator.async_force_refresh()
    assert len(client.list_calls()) == 2  # AliExpress is not asked again within 10 minutes
    assert tracker.track.await_count == 2  # carriers are


async def test_diagnostics_redacted(hass: HomeAssistant, hass_storage: dict) -> None:
    entry = await setup_with_parcels(hass, hass_storage)
    dump = json.dumps(await async_get_config_entry_diagnostics(hass, entry), ensure_ascii=False)
    for secret in ("fakesecret42", "RK000000001LV", "8000000000000001", "Кабель USB-C", "Київ 1"):
        assert secret not in dump
    data = json.loads(dump)
    assert data["ali_state"] == "ok" and len(data["parcels"]) == 5
    assert {p["status"] for p in data["parcels"]} >= {"at_pickup_point", "problem"}
