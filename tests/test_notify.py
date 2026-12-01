"""Pushes through ha-notify-subscriptions: exact texts, one topic per install, one push per moment."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import ServiceValidationError
from pytest_homeassistant_custom_component.common import async_mock_service

from custom_components.aliexpress_orders import coordinator as coordinator_module
from custom_components.aliexpress_orders.carriers.base import CarrierEvent, CarrierResult
from custom_components.aliexpress_orders.merge import ParcelChange
from custom_components.aliexpress_orders.models import Carrier, HistoryEvent, Item, Parcel, ParcelStatus
from custom_components.aliexpress_orders.notify import ParcelNotifier, message_for, moments_for

from .coordinator_helpers import FakeClient, make_coordinator, mock_notifier

NOW = datetime(2026, 11, 30, 10, 0, tzinfo=UTC)


def parcel(carrier: Carrier = Carrier.UKRPOSHTA, location: str | None = "Київ 1", items: int = 1) -> Parcel:
    return Parcel(
        id="RK000000001LV",
        items=[
            Item("1", f"L{n}", "Паяльник T12" if n == 0 else f"Item {n}", None, 1, None, None) for n in range(items)
        ],
        orders=["1"],
        mail_no="RK000000001LV",
        origin_mail_no=None,
        shipping_method=None,
        carrier=carrier,
        carrier_ref="RK000000001LV",
        carrier_since=NOW,
        status=ParcelStatus.IN_TRANSIT,
        status_text="Повернення відправнику",
        location=location,
        eta=None,
        history=[HistoryEvent(NOW, carrier.value, "31200", "Повернення відправнику")],
        delivered_at=None,
        created_at=NOW,
        updated_at=NOW,
    )


def test_messages_exact() -> None:
    assert message_for(parcel(), "handed_over") == (
        "📦 Посилка в Укрпошті",
        "Паяльник T12 (RK000000001LV)\nМожна переадресувати на поштомат у застосунку Укрпошти.",
    )
    assert message_for(parcel(Carrier.NOVAPOSHTA, items=3), "handed_over") == (
        "📦 Посилка в Новій пошті",
        "Паяльник T12 і ще 2 (RK000000001LV)",
    )
    assert message_for(parcel(Carrier.MEEST), "handed_over")[0] == "📦 Посилка в Meest"
    assert message_for(parcel(), "at_pickup_point") == ("📬 Чекає на отримання", "Паяльник T12\nКиїв 1")
    assert message_for(parcel(location=None), "at_pickup_point") == ("📬 Чекає на отримання", "Паяльник T12")
    assert message_for(parcel(), "problem") == (
        "⚠️ Проблема з посилкою",
        "Паяльник T12 (RK000000001LV): Повернення відправнику",
    )


def test_moments_for() -> None:
    S = ParcelStatus
    assert moments_for(ParcelChange("x", S.IN_TRANSIT, S.IN_TRANSIT, True)) == ["handed_over"]
    assert moments_for(ParcelChange("x", S.IN_TRANSIT, S.AT_PICKUP_POINT, True)) == ["handed_over", "at_pickup_point"]
    assert moments_for(ParcelChange("x", S.IN_TRANSIT, S.PROBLEM, False)) == ["problem"]
    assert moments_for(ParcelChange("x", S.PROBLEM, S.RETURNING, False)) == ["problem"]
    assert moments_for(ParcelChange("x", None, S.IN_TRANSIT, False)) == []
    assert moments_for(ParcelChange("x", S.AT_PICKUP_POINT, S.DELIVERED, False)) == []


async def test_topic_created_once(hass: HomeAssistant) -> None:
    topics = async_mock_service(hass, "notify_subscriptions", "set_topic")
    sends = async_mock_service(hass, "notify_subscriptions", "send")
    first = ParcelNotifier(hass)
    await first.async_parcel_moment(parcel(), "handed_over")
    await ParcelNotifier(hass).async_session_expired()  # a second account, or after a restart
    assert [call.data for call in topics] == [
        {"id": "parcels", "name": "Посилки", "icon": "mdi:package-variant-closed", "default_mode": "off"}
    ]
    assert [call.data["topic"] for call in sends] == ["parcels", "parcels"]
    assert sends[1].data == {
        "topic": "parcels",
        "title": "AliExpress: сесія закінчилась",
        "message": "Встав cookies заново: Налаштування → Пристрої та служби → AliExpress Orders.",
    }


async def test_moment_deduplicated(hass: HomeAssistant) -> None:
    async_mock_service(hass, "notify_subscriptions", "set_topic")
    sends = async_mock_service(hass, "notify_subscriptions", "send")
    p = parcel()
    notifier = ParcelNotifier(hass)
    await notifier.async_parcel_moment(p, "at_pickup_point")
    await notifier.async_parcel_moment(p, "at_pickup_point")
    assert len(sends) == 1 and p.notified == {"at_pickup_point"}


async def test_no_notify_subscriptions_is_silent(hass: HomeAssistant) -> None:
    p = parcel()
    await ParcelNotifier(hass).async_parcel_moment(p, "problem")  # no service: nothing raised
    assert p.notified == {"problem"}


async def test_send_failure_is_not_raised(hass: HomeAssistant) -> None:
    async_mock_service(hass, "notify_subscriptions", "set_topic")

    async def broken(call: ServiceCall) -> None:
        raise ServiceValidationError("unknown topic")

    hass.services.async_register("notify_subscriptions", "send", broken)
    p = parcel()
    await ParcelNotifier(hass).async_parcel_moment(p, "problem")
    assert p.notified == {"problem"}


async def test_first_sync_silent_then_pushes(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def pause(seconds: float) -> None:
        return None

    monkeypatch.setattr(coordinator_module, "_pause", pause)
    await hass.config.async_set_time_zone("Europe/Kyiv")

    class Tracker:
        carrier = Carrier.UKRPOSHTA
        answer: CarrierResult | None = None

        async def track(self, number: str) -> CarrierResult | None:
            return self.answer

    tracker, notifier = Tracker(), mock_notifier()
    freezer.move_to(NOW)
    coordinator, _ = await make_coordinator(hass, FakeClient(), {Carrier.UKRPOSHTA: tracker}, notifier)
    await coordinator.async_refresh()
    assert notifier.async_parcel_moment.await_count == 0
    tracker.answer = CarrierResult(
        Carrier.UKRPOSHTA,
        "RC000000002EE",
        ParcelStatus.AT_PICKUP_POINT,
        (CarrierEvent(NOW, "21700", "Прибуло до Відділення", "Київ 1"),),
        "Київ 1",
        None,
    )
    freezer.move_to(NOW + timedelta(hours=6))
    await coordinator.async_refresh()
    moments = [call.args[1] for call in notifier.async_parcel_moment.await_args_list]
    assert moments == ["handed_over", "at_pickup_point"]
    assert notifier.async_parcel_moment.await_args_list[0].args[0].id == "RC000000002EE"


async def test_ensure_topic_without_notify_subscriptions_does_nothing(hass: HomeAssistant) -> None:
    await ParcelNotifier(hass).async_ensure_topic()  # no notify_subscriptions: no error, no flag
    topics = async_mock_service(hass, "notify_subscriptions", "set_topic")
    await ParcelNotifier(hass).async_ensure_topic()
    assert len(topics) == 1


async def test_topic_created_on_the_first_sync(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The owner must be able to subscribe before any parcel moment happens."""

    async def pause(seconds: float) -> None:
        return None

    monkeypatch.setattr(coordinator_module, "_pause", pause)
    topics = async_mock_service(hass, "notify_subscriptions", "set_topic")
    sends = async_mock_service(hass, "notify_subscriptions", "send")
    freezer.move_to(NOW)
    coordinator, _ = await make_coordinator(hass, FakeClient(), {}, ParcelNotifier(hass))
    await coordinator.async_refresh()
    assert len(topics) == 1 and sends == []  # the topic exists, the first sync stays silent
    freezer.move_to(NOW + timedelta(hours=1))
    await coordinator.async_refresh()
    assert len(topics) == 1


async def test_topic_created_as_soon_as_notify_subscriptions_loads(hass: HomeAssistant) -> None:
    """At startup our integration may come up before ha-notify-subscriptions: do not wait an hour for the topic."""
    from homeassistant.setup import async_setup_component

    from custom_components.aliexpress_orders.const import DOMAIN

    assert await async_setup_component(hass, DOMAIN, {})
    await hass.async_block_till_done()
    topics = async_mock_service(hass, "notify_subscriptions", "set_topic")  # it loads later
    await hass.async_block_till_done()
    assert [call.data["id"] for call in topics] == ["parcels"]
    async_mock_service(hass, "notify_subscriptions", "send")
    await hass.async_block_till_done()
    assert len(topics) == 1


async def test_topic_created_at_setup_when_notify_subscriptions_is_already_there(hass: HomeAssistant) -> None:
    from homeassistant.setup import async_setup_component

    from custom_components.aliexpress_orders.const import DOMAIN

    topics = async_mock_service(hass, "notify_subscriptions", "set_topic")
    assert await async_setup_component(hass, DOMAIN, {})
    await hass.async_block_till_done()
    assert len(topics) == 1
