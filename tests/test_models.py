"""Parcel models survive a round trip through the store."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta, timezone

from custom_components.aliexpress_orders.models import Carrier, HistoryEvent, Item, Parcel, ParcelStatus

KYIV = timezone(timedelta(hours=2))


def _parcel() -> Parcel:
    created = datetime(2026, 11, 20, 9, 0, tzinfo=UTC)
    return Parcel(
        id="RK000000001LV",
        items=[Item("8000000000000001", "9000000000001", "Паяльник T12", None, 1, "Колір: чорний", "Store 1")],
        orders=["8000000000000001"],
        mail_no="RK000000001LV",
        origin_mail_no="AP00000000000001",
        shipping_method="AliExpress Selection Standard",
        carrier=Carrier.UKRPOSHTA,
        carrier_ref="RK000000001LV",
        carrier_since=datetime(2026, 11, 28, 10, 19, tzinfo=KYIV),
        status=ParcelStatus.IN_TRANSIT,
        status_text="Прямує до України",
        location="Естонія",
        eta=None,
        history=[HistoryEvent(datetime(2026, 11, 28, 8, 19, tzinfo=UTC), "ukrposhta", "17100", "Прийнято")],
        delivered_at=None,
        created_at=created,
        updated_at=created + timedelta(days=8),
        last_probe=None,
        last_ali_tracking=created,
        probe_now=False,
        notified={"handed_over", "at_pickup_point"},
        carrier_hint="Ukrposhta",
    )


def test_parcel_roundtrip() -> None:
    parcel = _parcel()
    assert Parcel.from_dict(parcel.to_dict()) == parcel


def test_to_dict_is_json_ready() -> None:
    data = _parcel().to_dict()
    assert data["carrier"] == "ukrposhta" and data["status"] == "in_transit"
    assert data["carrier_since"] == "2026-11-28T10:19:00+02:00"
    assert data["notified"] == ["at_pickup_point", "handed_over"]
    assert data["history"][0] == {
        "time": "2026-11-28T08:19:00+00:00",
        "source": "ukrposhta",
        "code": "17100",
        "text": "Прийнято",
    }


def test_enum_values() -> None:
    assert [s.value for s in ParcelStatus] == [
        "awaiting_shipment",
        "in_transit",
        "at_pickup_point",
        "delivered",
        "returning",
        "problem",
        "unknown",
    ]
    assert [c.value for c in Carrier] == ["aliexpress", "ukrposhta", "novaposhta", "meest", "unknown"]
