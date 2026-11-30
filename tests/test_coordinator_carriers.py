"""The coordinator's carrier side: finding the carrier, polling it, quiet hours, events, restarts."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import async_capture_events

from custom_components.aliexpress_orders import coordinator as coordinator_module
from custom_components.aliexpress_orders.carriers.base import CarrierError, CarrierEvent, CarrierResult
from custom_components.aliexpress_orders.const import EVENT_HANDED_OVER, EVENT_STATUS_CHANGED
from custom_components.aliexpress_orders.coordinator import ParcelsCoordinator
from custom_components.aliexpress_orders.models import Carrier, ParcelStatus
from custom_components.aliexpress_orders.store import ParcelStore

from .coordinator_helpers import FakeClient, make_coordinator

RC = "RC000000002EE"
NOON = datetime(2026, 11, 30, 10, 0, tzinfo=UTC)  # 12:00 in Kyiv
UP, NP, MEEST = Carrier.UKRPOSHTA, Carrier.NOVAPOSHTA, Carrier.MEEST


class FakeTracker:
    def __init__(self, carrier: Carrier) -> None:
        self.carrier = carrier
        self.calls: list[str] = []
        self.answer: CarrierResult | Exception | None = None

    async def track(self, number: str) -> CarrierResult | None:
        self.calls.append(number)
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer


def result(carrier: Carrier, status: ParcelStatus = ParcelStatus.IN_TRANSIT, code: str = "17100") -> CarrierResult:
    event = CarrierEvent(NOON - timedelta(hours=2), code, "Подія", "Київ")
    return CarrierResult(carrier, RC, status, (event,), "Київ", None)


@pytest.fixture(autouse=True)
async def kyiv(hass: HomeAssistant, monkeypatch: pytest.MonkeyPatch) -> None:
    await hass.config.async_set_time_zone("Europe/Kyiv")

    async def pause(seconds: float) -> None:
        return None

    monkeypatch.setattr(coordinator_module, "_pause", pause)


@pytest.fixture
def trackers() -> dict[Carrier, FakeTracker]:
    return {carrier: FakeTracker(carrier) for carrier in (UP, NP, MEEST)}


async def synced(hass: HomeAssistant, trackers: dict) -> ParcelsCoordinator:
    coordinator, _ = await make_coordinator(hass, FakeClient(), trackers)
    await coordinator.async_sync_aliexpress(NOON)
    return coordinator


def calls(trackers: dict) -> dict[Carrier, list[str]]:
    return {carrier: list(t.calls) for carrier, t in trackers.items() if t.calls}


async def test_known_carrier_polled_hourly_not_at_night(hass: HomeAssistant, trackers: dict) -> None:
    coordinator = await synced(hass, trackers)
    trackers[UP].answer = result(UP)
    await coordinator.async_poll_carriers(NOON)
    assert coordinator.data[RC].carrier is UP
    for t in trackers.values():
        t.calls.clear()
    await coordinator.async_poll_carriers(datetime(2026, 12, 1, 1, 0, tzinfo=UTC))  # 03:00 in Kyiv
    assert calls(trackers) == {}
    await coordinator.async_poll_carriers(datetime(2026, 12, 1, 5, 0, tzinfo=UTC))  # 07:00 in Kyiv
    assert calls(trackers) == {UP: [RC]}


async def test_detection_order_and_cache(hass: HomeAssistant, trackers: dict) -> None:
    coordinator = await synced(hass, trackers)
    trackers[NP].answer = result(NP)
    await coordinator.async_poll_carriers(NOON)
    assert calls(trackers) == {UP: [RC], NP: [RC]}
    assert coordinator.data[RC].carrier is NP
    for t in trackers.values():
        t.calls.clear()
    await coordinator.async_poll_carriers(NOON + timedelta(hours=1))
    assert calls(trackers) == {NP: [RC]}


async def test_aliexpress_hint_goes_first(hass: HomeAssistant, trackers: dict) -> None:
    coordinator = await synced(hass, trackers)
    coordinator.data[RC].carrier_hint = "Nova"
    trackers[NP].answer = result(NP)
    await coordinator.async_poll_carriers(NOON)
    assert calls(trackers) == {NP: [RC]}


async def test_probe_interval_and_trigger(hass: HomeAssistant, trackers: dict) -> None:
    coordinator = await synced(hass, trackers)
    await coordinator.async_poll_carriers(NOON)
    assert calls(trackers) == {UP: [RC], NP: [RC], MEEST: [RC]}
    assert coordinator.data[RC].last_probe == NOON
    for t in trackers.values():
        t.calls.clear()
    await coordinator.async_poll_carriers(NOON + timedelta(hours=1))
    assert calls(trackers) == {}
    coordinator.data[RC].probe_now = True
    await coordinator.async_poll_carriers(NOON + timedelta(hours=2))
    assert calls(trackers) == {UP: [RC], NP: [RC], MEEST: [RC]}
    assert coordinator.data[RC].probe_now is False
    for t in trackers.values():
        t.calls.clear()
    await coordinator.async_poll_carriers(NOON + timedelta(hours=8))
    assert len(calls(trackers)) == 3


async def test_carrier_error_keeps_parcel(hass: HomeAssistant, trackers: dict) -> None:
    coordinator = await synced(hass, trackers)
    before = coordinator.data[RC].to_dict()
    trackers[UP].answer = CarrierError("Ukrposhta: HTTP 502")
    await coordinator.async_poll_carriers(NOON)
    assert coordinator.data[RC].to_dict() == before  # no carrier, no status change, not counted as a probe
    trackers[UP].answer = result(UP)
    await coordinator.async_poll_carriers(NOON + timedelta(hours=1))
    trackers[UP].answer = CarrierError("Ukrposhta: TimeoutError")
    await coordinator.async_poll_carriers(NOON + timedelta(hours=2))
    assert coordinator.data[RC].carrier is UP and coordinator.data[RC].status is ParcelStatus.IN_TRANSIT


async def test_delivered_parcels_are_not_polled(hass: HomeAssistant, trackers: dict) -> None:
    coordinator = await synced(hass, trackers)
    trackers[UP].answer = result(UP, ParcelStatus.DELIVERED, "41000")
    await coordinator.async_poll_carriers(NOON)
    trackers[UP].calls.clear()
    await coordinator.async_poll_carriers(NOON + timedelta(hours=1))
    assert trackers[UP].calls == []


async def test_events_fired_after_first_sync_only(
    hass: HomeAssistant, trackers: dict, freezer: FrozenDateTimeFactory
) -> None:
    status_events = async_capture_events(hass, EVENT_STATUS_CHANGED)
    handover_events = async_capture_events(hass, EVENT_HANDED_OVER)
    freezer.move_to(NOON)
    coordinator, _ = await make_coordinator(hass, FakeClient(), trackers)
    await coordinator.async_refresh()  # first sync: silent
    await hass.async_block_till_done()
    assert status_events == [] and handover_events == []
    trackers[UP].answer = result(UP, ParcelStatus.AT_PICKUP_POINT, "21700")
    freezer.move_to(NOON + timedelta(hours=6))
    await coordinator.async_refresh()
    await hass.async_block_till_done()
    assert [e.data for e in handover_events] == [
        {"parcel_id": RC, "carrier": "ukrposhta", "carrier_ref": RC, "title": "Паяльник T12"}
    ]
    assert [e.data for e in status_events] == [
        {
            "parcel_id": RC,
            "old_status": "in_transit",
            "new_status": "at_pickup_point",
            "carrier": "ukrposhta",
            "title": "Паяльник T12",
        }
    ]


async def test_restart_keeps_state_and_dedupe(
    hass: HomeAssistant, trackers: dict, freezer: FrozenDateTimeFactory
) -> None:
    status_events = async_capture_events(hass, EVENT_STATUS_CHANGED)
    freezer.move_to(NOON)
    trackers[UP].answer = result(UP)
    first, entry = await make_coordinator(hass, FakeClient(), trackers)
    await first.async_refresh()
    first.data[RC].notified.add("handed_over")
    await first.async_save()
    second = ParcelsCoordinator(hass, entry, FakeClient(), trackers, ParcelStore(hass, entry.entry_id), None)
    await second.async_load()
    assert {pid: p.to_dict() for pid, p in second.data.items()} == {pid: p.to_dict() for pid, p in first.data.items()}
    assert second.data[RC].notified == {"handed_over"} and second.state.initialized
    freezer.move_to(NOON + timedelta(hours=1))
    await second.async_refresh()
    await hass.async_block_till_done()
    assert status_events == []
