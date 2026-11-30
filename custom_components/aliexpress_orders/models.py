"""Parcels as the integration keeps them: one parcel per tracking number, built from orders and carriers."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from typing import Any


class ParcelStatus(StrEnum):
    """Where the parcel is (names shared with the ha-parcel-integrations family, plus awaiting_shipment)."""

    AWAITING_SHIPMENT = "awaiting_shipment"
    IN_TRANSIT = "in_transit"
    AT_PICKUP_POINT = "at_pickup_point"
    DELIVERED = "delivered"
    RETURNING = "returning"
    PROBLEM = "problem"
    UNKNOWN = "unknown"


class Carrier(StrEnum):
    """Who has the parcel: AliExpress until a Ukrainian carrier knows the number."""

    ALIEXPRESS = "aliexpress"
    UKRPOSHTA = "ukrposhta"
    NOVAPOSHTA = "novaposhta"
    MEEST = "meest"
    UNKNOWN = "unknown"


@dataclass
class Item:
    """One order line inside a parcel."""

    order_id: str
    order_line_id: str
    title: str
    image: str | None
    quantity: int
    sku: str | None
    store: str | None


@dataclass
class HistoryEvent:
    """One step of the route; `source` is "aliexpress" or a carrier value."""

    time: datetime
    source: str
    code: str
    text: str


@dataclass
class Parcel:
    """A parcel keyed by its tracking number (or `order:<id>` before AliExpress ships it)."""

    id: str
    items: list[Item]
    orders: list[str]
    mail_no: str | None
    origin_mail_no: str | None
    shipping_method: str | None
    carrier: Carrier
    carrier_ref: str | None
    carrier_since: datetime | None
    status: ParcelStatus
    status_text: str
    location: str | None
    eta: datetime | None
    history: list[HistoryEvent]
    delivered_at: datetime | None
    created_at: datetime
    updated_at: datetime
    last_probe: datetime | None = None
    last_ali_tracking: datetime | None = None
    probe_now: bool = False
    notified: set[str] = field(default_factory=set)
    carrier_hint: str | None = None  # the local carrier as AliExpress names it («Ukrposhta», «Nova»)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "items": [vars(item).copy() for item in self.items],
            "orders": list(self.orders),
            "mail_no": self.mail_no,
            "origin_mail_no": self.origin_mail_no,
            "shipping_method": self.shipping_method,
            "carrier": self.carrier.value,
            "carrier_ref": self.carrier_ref,
            "carrier_since": _iso(self.carrier_since),
            "status": self.status.value,
            "status_text": self.status_text,
            "location": self.location,
            "eta": _iso(self.eta),
            "history": [
                {"time": event.time.isoformat(), "source": event.source, "code": event.code, "text": event.text}
                for event in self.history
            ],
            "delivered_at": _iso(self.delivered_at),
            "created_at": self.created_at.isoformat(),
            "updated_at": self.updated_at.isoformat(),
            "last_probe": _iso(self.last_probe),
            "last_ali_tracking": _iso(self.last_ali_tracking),
            "probe_now": self.probe_now,
            "notified": sorted(self.notified),
            "carrier_hint": self.carrier_hint,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Parcel:
        return cls(
            id=data["id"],
            items=[Item(**item) for item in data["items"]],
            orders=list(data["orders"]),
            mail_no=data["mail_no"],
            origin_mail_no=data["origin_mail_no"],
            shipping_method=data["shipping_method"],
            carrier=Carrier(data["carrier"]),
            carrier_ref=data["carrier_ref"],
            carrier_since=_dt(data["carrier_since"]),
            status=ParcelStatus(data["status"]),
            status_text=data["status_text"],
            location=data["location"],
            eta=_dt(data["eta"]),
            history=[
                HistoryEvent(datetime.fromisoformat(e["time"]), e["source"], e["code"], e["text"])
                for e in data["history"]
            ],
            delivered_at=_dt(data["delivered_at"]),
            created_at=datetime.fromisoformat(data["created_at"]),
            updated_at=datetime.fromisoformat(data["updated_at"]),
            last_probe=_dt(data.get("last_probe")),
            last_ali_tracking=_dt(data.get("last_ali_tracking")),
            probe_now=bool(data.get("probe_now", False)),
            notified=set(data.get("notified", [])),
            carrier_hint=data.get("carrier_hint"),
        )


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value is not None else None


def _dt(value: str | None) -> datetime | None:
    return datetime.fromisoformat(value) if value else None
