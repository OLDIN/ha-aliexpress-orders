"""Orders, AliExpress tracking and carrier answers become parcels: every status rule lives in merge.py."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from custom_components.aliexpress_orders.aliexpress.orders import AliEvent, Order, OrderLine, OrderState, TrackingLine
from custom_components.aliexpress_orders.carriers.base import CarrierEvent, CarrierResult
from custom_components.aliexpress_orders.merge import (
    ParcelChange,
    merge_ali,
    merge_carrier,
    parcel_title,
    purge,
    visible,
)
from custom_components.aliexpress_orders.models import Carrier, Parcel, ParcelStatus

NOW = datetime(2026, 11, 30, 12, 0, tzinfo=UTC)
RK, RC = "RK000000001LV", "RC000000002EE"


def t(day: int, hour: int = 12) -> datetime:
    return datetime(2026, 11, day, hour, tzinfo=UTC)


def line(n: int, title: str | None = None) -> OrderLine:
    return OrderLine(f"L{n}", title or f"Item {n}", None, 1, None, f"P{n}", f"S{n}")


def order(oid: str, state: OrderState, *lines: OrderLine) -> Order:
    return Order(oid, state, state.value, "Store 1", lines)


def track(mail_no: str | None, *events: tuple[datetime, str, str], skus: tuple[str, ...] | None = None, hint=None):
    return TrackingLine(
        mail_no,
        "AP0",
        "AliExpress Selection Standard",
        hint,
        tuple(AliEvent(at, code, text) for at, code, text in events),
        None,
        skus,
    )


SHIPPED_EVENTS = ((t(20), "AE_GWMS_OUTBOUND", "Package left warehouse."), (t(24), "AE_LH_DEPART", "Flight departed"))


def test_unshipped_order_becomes_pseudo_parcel() -> None:
    parcels: dict[str, Parcel] = {}
    changes = merge_ali(parcels, [order("1", OrderState.AWAITING_SHIPMENT, line(1))], {"1": ()}, NOW)
    parcel = parcels["order:1"]
    assert parcel.status is ParcelStatus.AWAITING_SHIPMENT and parcel.carrier is Carrier.ALIEXPRESS
    assert parcel.mail_no is None and [i.title for i in parcel.items] == ["Item 1"]
    assert parcel.status_text == "Очікує відправки"
    assert changes == [ParcelChange("order:1", None, ParcelStatus.AWAITING_SHIPMENT, False)]


def test_unpaid_and_closed_without_carrier_hidden() -> None:
    parcels: dict[str, Parcel] = {}
    merge_ali(
        parcels,
        [order("1", OrderState.UNPAID, line(1)), order("2", OrderState.CLOSED, line(2))],
        {"1": (), "2": ()},
        NOW,
    )
    assert parcels == {}
    merge_ali(parcels, [order("3", OrderState.SHIPPED, line(3))], {"3": (track(RK, *SHIPPED_EVENTS),)}, NOW)
    merge_ali(parcels, [order("3", OrderState.CLOSED, line(3))], {"3": (track(RK, *SHIPPED_EVENTS),)}, NOW)
    assert parcels == {}  # closed before a local carrier had it
    merge_ali(parcels, [order("4", OrderState.SHIPPED, line(4))], {"4": (track(RC, *SHIPPED_EVENTS),)}, NOW)
    merge_carrier(parcels[RC], _up_result(RC, "17100", t(28)), NOW)
    merge_ali(parcels, [order("4", OrderState.CLOSED, line(4))], {}, NOW)
    assert RC in parcels  # the carrier has it: the carrier decides


def test_pseudo_parcel_replaced_by_mail_no() -> None:
    parcels: dict[str, Parcel] = {}
    merge_ali(parcels, [order("1", OrderState.AWAITING_SHIPMENT, line(1))], {"1": ()}, NOW - timedelta(days=3))
    created = parcels["order:1"].created_at
    changes = merge_ali(parcels, [order("1", OrderState.SHIPPED, line(1))], {"1": (track(RK, *SHIPPED_EVENTS),)}, NOW)
    assert list(parcels) == [RK]
    assert parcels[RK].created_at == created
    assert changes == [ParcelChange(RK, ParcelStatus.AWAITING_SHIPMENT, ParcelStatus.IN_TRANSIT, False)]


def test_split_and_consolidation() -> None:
    a = order("A", OrderState.SHIPPED, line(1, "a1"), line(2, "a2"))
    b = order("B", OrderState.SHIPPED, line(3, "b1"))
    tracking = {
        "A": (track(RK, *SHIPPED_EVENTS, skus=("S1",)), track(RC, *SHIPPED_EVENTS, skus=("S2",))),
        "B": (track(RK, *SHIPPED_EVENTS, skus=("S3",)),),
    }
    parcels: dict[str, Parcel] = {}
    for _ in range(2):
        merge_ali(parcels, [a, b], tracking, NOW)
    assert sorted(parcels) == [RC, RK]
    assert [i.title for i in parcels[RK].items] == ["a1", "b1"] and parcels[RK].orders == ["A", "B"]
    assert [i.title for i in parcels[RC].items] == ["a2"] and parcels[RC].orders == ["A"]
    assert len(parcels[RK].history) == 2  # the same AliExpress events are not doubled


def test_items_without_sku_ids_take_all_lines() -> None:
    parcels: dict[str, Parcel] = {}
    merge_ali(parcels, [order("A", OrderState.SHIPPED, line(1), line(2))], {"A": (track(RK, *SHIPPED_EVENTS),)}, NOW)
    assert [i.title for i in parcels[RK].items] == ["Item 1", "Item 2"]


def test_ali_status_rules() -> None:
    def status_after(*events: tuple[datetime, str, str]) -> Parcel:
        parcels: dict[str, Parcel] = {}
        merge_ali(parcels, [order("1", OrderState.SHIPPED, line(1))], {"1": (track(RK, *events),)}, NOW)
        return parcels[RK]

    assert status_after(*SHIPPED_EVENTS, (t(28), "AE_GTMS_STA_SIGNED", "x")).status is ParcelStatus.AT_PICKUP_POINT
    delivered = status_after(*SHIPPED_EVENTS, (t(28), "AE_GTMS_STA_SIGNED", "x"), (t(29), "AE_GTMS_SIGNED", "x"))
    assert delivered.status is ParcelStatus.DELIVERED and delivered.delivered_at == t(29)
    assert status_after(*SHIPPED_EVENTS, (t(28), "AE_GTMS_DEL_FAILURE", "x")).status is ParcelStatus.IN_TRANSIT
    assert status_after().status is ParcelStatus.IN_TRANSIT


def test_ali_texts_go_through_the_code_table() -> None:
    parcels: dict[str, Parcel] = {}
    events = ((t(28), "AE_GTMS_DEL_FAILURE", "Your package has been changed to self-pick up."),)
    merge_ali(parcels, [order("1", OrderState.SHIPPED, line(1))], {"1": (track(RK, *events),)}, NOW)
    assert parcels[RK].history[-1].text == "Змінено на самовивіз" and parcels[RK].status_text == "Змінено на самовивіз"
    assert parcels[RK].history[-1].source == "aliexpress"


def test_finished_order_closes_parcel() -> None:
    parcels: dict[str, Parcel] = {}
    merge_ali(parcels, [order("1", OrderState.SHIPPED, line(1))], {"1": (track(RK, *SHIPPED_EVENTS),)}, NOW)
    changes = merge_ali(parcels, [order("1", OrderState.FINISHED, line(1))], {}, NOW)
    assert parcels[RK].status is ParcelStatus.DELIVERED and parcels[RK].delivered_at == NOW
    assert changes == [ParcelChange(RK, ParcelStatus.IN_TRANSIT, ParcelStatus.DELIVERED, False)]


def test_finished_order_without_tracking_makes_no_parcel() -> None:
    parcels: dict[str, Parcel] = {}
    merge_ali(parcels, [order("1", OrderState.FINISHED, line(1))], {"1": ()}, NOW)
    assert parcels == {}


def _up_result(number: str, code: str, at: datetime, status=ParcelStatus.IN_TRANSIT, text="Подія") -> CarrierResult:
    return CarrierResult(Carrier.UKRPOSHTA, number, status, (CarrierEvent(at, code, text, "Київ"),), "Київ", None)


def test_merge_carrier_first_time_hands_over() -> None:
    parcels: dict[str, Parcel] = {}
    merge_ali(parcels, [order("1", OrderState.SHIPPED, line(1))], {"1": (track(RK, *SHIPPED_EVENTS),)}, NOW)
    first = merge_carrier(parcels[RK], _up_result(RK, "17100", t(28)), NOW)
    assert first == ParcelChange(RK, ParcelStatus.IN_TRANSIT, ParcelStatus.IN_TRANSIT, True)
    p = parcels[RK]
    assert (p.carrier, p.carrier_ref, p.carrier_since, p.location) == (Carrier.UKRPOSHTA, RK, NOW, "Київ")
    assert merge_carrier(p, _up_result(RK, "17100", t(28)), NOW + timedelta(hours=1)) is None
    at_office = merge_carrier(p, _up_result(RK, "21700", t(29), ParcelStatus.AT_PICKUP_POINT), NOW + timedelta(hours=2))
    assert at_office == ParcelChange(RK, ParcelStatus.IN_TRANSIT, ParcelStatus.AT_PICKUP_POINT, False)
    assert p.carrier_since == NOW and p.last_probe == NOW + timedelta(hours=2)


def test_carrier_wins_after_handover() -> None:
    parcels: dict[str, Parcel] = {}
    o = order("1", OrderState.SHIPPED, line(1))
    merge_ali(parcels, [o], {"1": (track(RK, *SHIPPED_EVENTS),)}, NOW)
    merge_carrier(parcels[RK], _up_result(RK, "17100", t(28)), NOW)
    merge_ali(parcels, [o], {"1": (track(RK, *SHIPPED_EVENTS, (t(29), "AE_GTMS_STA_SIGNED", "x")),)}, NOW)
    assert parcels[RK].status is ParcelStatus.IN_TRANSIT
    merge_ali(parcels, [o], {"1": (track(RK, *SHIPPED_EVENTS, (t(30, 9), "AE_GTMS_SIGNED", "x")),)}, NOW)
    assert parcels[RK].status is ParcelStatus.DELIVERED and parcels[RK].delivered_at == t(30, 9)


def test_carrier_unknown_status_keeps_the_previous_one() -> None:
    parcels: dict[str, Parcel] = {}
    merge_ali(parcels, [order("1", OrderState.SHIPPED, line(1))], {"1": (track(RK, *SHIPPED_EVENTS),)}, NOW)
    merge_carrier(parcels[RK], _up_result(RK, "99999", t(28), ParcelStatus.UNKNOWN), NOW)
    assert parcels[RK].status is ParcelStatus.IN_TRANSIT


def test_carrier_delivered_sets_delivered_at_and_eta() -> None:
    parcels: dict[str, Parcel] = {}
    merge_ali(parcels, [order("1", OrderState.SHIPPED, line(1))], {"1": (track(RK, *SHIPPED_EVENTS),)}, NOW)
    result = CarrierResult(
        Carrier.NOVAPOSHTA,
        "20700000000001",
        ParcelStatus.DELIVERED,
        (CarrierEvent(t(29, 17), "9", "Отримано", "поштомат 1, Київ"),),
        "поштомат 1, Київ",
        t(29),
    )
    merge_carrier(parcels[RK], result, NOW)
    p = parcels[RK]
    assert p.status is ParcelStatus.DELIVERED and p.delivered_at == t(29, 17) and p.eta == t(29)
    assert p.carrier_ref == "20700000000001"


def test_history_merged_sorted_dedup() -> None:
    parcels: dict[str, Parcel] = {}
    o = order("1", OrderState.SHIPPED, line(1))
    merge_ali(parcels, [o], {"1": (track(RK, *SHIPPED_EVENTS),)}, NOW)
    merge_carrier(parcels[RK], _up_result(RK, "17100", t(22), text="Прийнято"), NOW)
    merge_carrier(parcels[RK], _up_result(RK, "17100", t(22), text="Прийнято"), NOW)
    merge_ali(parcels, [o], {"1": (track(RK, *SHIPPED_EVENTS),)}, NOW)
    history = parcels[RK].history
    assert [(e.source, e.code) for e in history] == [
        ("aliexpress", "AE_GWMS_OUTBOUND"),
        ("ukrposhta", "17100"),
        ("aliexpress", "AE_LH_DEPART"),
    ]
    assert parcels[RK].status_text == history[-1].text


def test_trigger_code_sets_probe_now_and_hint_is_kept() -> None:
    parcels: dict[str, Parcel] = {}
    o = order("1", OrderState.SHIPPED, line(1))
    merge_ali(parcels, [o], {"1": (track(RK, *SHIPPED_EVENTS),)}, NOW)
    assert parcels[RK].probe_now is False
    trigger = (t(29), "AE_CC_HO_OUT_SUCCESS", "Your package will soon be handed over")
    merge_ali(parcels, [o], {"1": (track(RK, *SHIPPED_EVENTS, trigger, hint="Ukrposhta"),)}, NOW)
    assert parcels[RK].probe_now is True and parcels[RK].carrier_hint == "Ukrposhta"
    assert parcels[RK].last_ali_tracking == NOW


def test_purge_and_visible() -> None:
    parcels: dict[str, Parcel] = {}
    for oid, mail in (("1", RK), ("2", RC), ("3", "RK000000003LV")):
        merge_ali(
            parcels, [order(oid, OrderState.SHIPPED, line(int(oid)))], {oid: (track(mail, *SHIPPED_EVENTS),)}, NOW
        )
    parcels[RK].status, parcels[RK].delivered_at = ParcelStatus.DELIVERED, NOW - timedelta(days=15)
    parcels[RC].status, parcels[RC].delivered_at = ParcelStatus.DELIVERED, NOW - timedelta(days=61)
    parcels["RK000000003LV"].updated_at = NOW - timedelta(days=61)
    assert not visible(parcels[RK], NOW) and visible(parcels["RK000000003LV"], NOW)
    parcels[RK].delivered_at = NOW - timedelta(days=13)
    assert visible(parcels[RK], NOW)
    purge(parcels, NOW)
    assert list(parcels) == [RK]


def test_parcel_title() -> None:
    parcels: dict[str, Parcel] = {}
    merge_ali(parcels, [order("1", OrderState.SHIPPED, line(1))], {"1": (track(RK, *SHIPPED_EVENTS),)}, NOW)
    assert parcel_title(parcels[RK]) == "Item 1"
    long_title = "Паяльна станція T12 з цифровим дисплеєм і набором жал"
    merge_ali(
        parcels,
        [order("2", OrderState.SHIPPED, line(2, long_title), line(3), line(4))],
        {"2": (track(RC, *SHIPPED_EVENTS),)},
        NOW,
    )
    assert parcel_title(parcels[RC]) == long_title[:40] + "… і ще 2"
