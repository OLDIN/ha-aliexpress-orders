"""Turn orders, AliExpress tracking and carrier answers into parcels. Every status rule lives here.

- A parcel is keyed by its tracking number; an order AliExpress has not shipped yet is `order:<id>`.
- Until a Ukrainian carrier knows the parcel, its status comes from the AliExpress codes;
  afterwards the carrier decides, except that AliExpress «delivered» counts when the carrier is silent.
- AliExpress and carrier events share one timeline, without duplicates.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta

from .aliexpress.codes import TRIGGER_CODES, ali_event_text
from .aliexpress.orders import Order, OrderLine, OrderState, TrackingLine
from .carriers.base import CarrierResult
from .const import PURGE_AFTER, VISIBLE_DELIVERED
from .models import Carrier, HistoryEvent, Item, Parcel, ParcelStatus

ALIEXPRESS = "aliexpress"
AWAITING_TEXT = "Очікує відправки"
_SIGNED = "AE_GTMS_SIGNED"
_AT_PICKUP = "AE_GTMS_STA_SIGNED"
_LOCAL = (Carrier.UKRPOSHTA, Carrier.NOVAPOSHTA, Carrier.MEEST)
_FINAL = (ParcelStatus.DELIVERED, ParcelStatus.RETURNING)
_TITLE_LENGTH = 40


@dataclass(frozen=True)
class ParcelChange:
    parcel_id: str
    old_status: ParcelStatus | None  # None for a parcel seen for the first time
    new_status: ParcelStatus
    handed_over: bool  # a Ukrainian carrier has just been found


def merge_ali(
    parcels: dict[str, Parcel],
    orders: Iterable[Order],
    tracking: Mapping[str, tuple[TrackingLine, ...]],
    now: datetime,
) -> list[ParcelChange]:
    """Apply one AliExpress sync; `tracking` holds only the orders whose tracking was fetched this time."""
    before = {pid: p.status for pid, p in parcels.items()}
    inherited: dict[str, ParcelStatus] = {}  # new parcel id -> status of the pseudo-parcel it replaces
    for order in orders:
        pseudo_id = f"order:{order.order_id}"
        if order.state is OrderState.UNPAID:
            continue
        if order.state is OrderState.CLOSED:
            _drop_order(parcels, order.order_id)
            continue
        lines = tracking.get(order.order_id)
        if lines is not None:
            shipped = [line for line in lines if line.mail_no]
            if shipped:
                pseudo = parcels.pop(pseudo_id, None)
                for line in shipped:
                    parcel = _ali_parcel(parcels, order, line, now, pseudo)
                    if pseudo is not None and line.mail_no not in before:
                        inherited[parcel.id] = pseudo.status
            elif order.state is not OrderState.FINISHED and pseudo_id not in parcels:
                parcels[pseudo_id] = _pseudo_parcel(order, now)
            elif order.state is OrderState.FINISHED:
                parcels.pop(pseudo_id, None)
        if order.state is OrderState.FINISHED:
            for parcel in parcels.values():
                if order.order_id in parcel.orders and parcel.status not in _FINAL:
                    parcel.status, parcel.delivered_at, parcel.updated_at = ParcelStatus.DELIVERED, now, now

    changes = []
    for pid, parcel in parcels.items():
        old = before.get(pid, inherited.get(pid))
        if old is not parcel.status or (pid not in before and pid not in inherited):
            changes.append(ParcelChange(pid, old, parcel.status, False))
    return changes


def merge_carrier(parcel: Parcel, result: CarrierResult, now: datetime) -> ParcelChange | None:
    """Apply a carrier's answer; the first one hands the parcel over to that carrier."""
    old = parcel.status
    handed_over = parcel.carrier is not result.carrier
    if handed_over:
        parcel.carrier, parcel.carrier_since = result.carrier, now
    parcel.carrier_ref = result.carrier_ref
    added = _add_history(parcel, (HistoryEvent(e.time, result.carrier.value, e.code, e.text) for e in result.events))
    parcel.location = result.location or parcel.location
    parcel.eta = result.eta or parcel.eta
    parcel.last_probe, parcel.probe_now = now, False
    if result.status is not ParcelStatus.UNKNOWN:
        parcel.status = result.status
        if result.status is ParcelStatus.DELIVERED and result.events:
            parcel.delivered_at = result.events[-1].time
    _apply_ali_signed(parcel)
    if added or handed_over or parcel.status is not old:
        parcel.updated_at = now
    if handed_over or parcel.status is not old:
        return ParcelChange(parcel.id, old, parcel.status, handed_over)
    return None


def purge(parcels: dict[str, Parcel], now: datetime) -> None:
    """Forget parcels delivered, or not updated, more than PURGE_AFTER days ago."""
    limit = now - timedelta(days=PURGE_AFTER)
    stale = [
        pid
        for pid, p in parcels.items()
        if (p.delivered_at is not None and p.delivered_at < limit) or p.updated_at < limit
    ]
    for pid in stale:
        del parcels[pid]


def visible(parcel: Parcel, now: datetime) -> bool:
    """Delivered parcels stay in the card for VISIBLE_DELIVERED days."""
    if parcel.status is not ParcelStatus.DELIVERED:
        return True
    return (parcel.delivered_at or parcel.updated_at) >= now - timedelta(days=VISIBLE_DELIVERED)


def parcel_title(parcel: Parcel) -> str:
    """«Паяльник T12», or «Паяльник T12 і ще 2» for a parcel with several items."""
    if not parcel.items:
        return parcel.mail_no or parcel.id
    first = parcel.items[0].title
    if len(first) > _TITLE_LENGTH:
        first = first[:_TITLE_LENGTH] + "…"
    return f"{first} і ще {len(parcel.items) - 1}" if len(parcel.items) > 1 else first


def _ali_parcel(
    parcels: dict[str, Parcel], order: Order, line: TrackingLine, now: datetime, pseudo: Parcel | None
) -> Parcel:
    assert line.mail_no is not None
    parcel = parcels.get(line.mail_no)
    if parcel is None:
        parcel = Parcel(
            id=line.mail_no,
            items=[],
            orders=[],
            mail_no=line.mail_no,
            origin_mail_no=None,
            shipping_method=None,
            carrier=Carrier.ALIEXPRESS,
            carrier_ref=None,
            carrier_since=None,
            status=ParcelStatus.IN_TRANSIT,
            status_text="",
            location=None,
            eta=None,
            history=[],
            delivered_at=None,
            created_at=pseudo.created_at if pseudo is not None else now,
            updated_at=now,
        )
        parcels[line.mail_no] = parcel
    if order.order_id not in parcel.orders:
        parcel.orders.append(order.order_id)
    known = {(item.order_id, item.order_line_id) for item in parcel.items}
    for order_line in _lines_in_package(order, line):
        if (order.order_id, order_line.order_line_id) not in known:
            parcel.items.append(_item(order, order_line))
    parcel.origin_mail_no = line.origin_mail_no or parcel.origin_mail_no
    parcel.shipping_method = line.shipping_method or parcel.shipping_method
    parcel.carrier_hint = line.carrier_hint or parcel.carrier_hint
    parcel.last_ali_tracking = now
    if parcel.carrier not in _LOCAL:
        parcel.eta = line.eta or parcel.eta
    added = _add_history(
        parcel, (HistoryEvent(e.time, ALIEXPRESS, e.code, ali_event_text(e.code, e.text)) for e in line.events)
    )
    if any(event.code in TRIGGER_CODES for event in added) and parcel.carrier not in _LOCAL:
        parcel.probe_now = True
    old = parcel.status
    if parcel.carrier not in _LOCAL:
        parcel.status = _ali_status(parcel)
    _apply_ali_signed(parcel)
    if added or parcel.status is not old:
        parcel.updated_at = now
    return parcel


def _pseudo_parcel(order: Order, now: datetime) -> Parcel:
    return Parcel(
        id=f"order:{order.order_id}",
        items=[_item(order, line) for line in order.lines],
        orders=[order.order_id],
        mail_no=None,
        origin_mail_no=None,
        shipping_method=None,
        carrier=Carrier.ALIEXPRESS,
        carrier_ref=None,
        carrier_since=None,
        status=ParcelStatus.AWAITING_SHIPMENT,
        status_text=AWAITING_TEXT,
        location=None,
        eta=None,
        history=[],
        delivered_at=None,
        created_at=now,
        updated_at=now,
    )


def _lines_in_package(order: Order, line: TrackingLine) -> list[OrderLine]:
    if not line.sku_ids:
        return list(order.lines)
    return [order_line for order_line in order.lines if order_line.sku_id in line.sku_ids]


def _item(order: Order, line: OrderLine) -> Item:
    return Item(order.order_id, line.order_line_id, line.title, line.image, line.quantity, line.sku, order.store)


def _add_history(parcel: Parcel, events: Iterable[HistoryEvent]) -> list[HistoryEvent]:
    """Add new events (by source, code and time), keep the timeline sorted, refresh the status text."""
    known = {(e.source, e.code, e.time) for e in parcel.history}
    added = []
    for event in events:
        key = (event.source, event.code, event.time)
        if key not in known:
            known.add(key)
            added.append(event)
    if added:
        parcel.history.extend(added)
        parcel.history.sort(key=lambda e: e.time)  # stable: equal times keep their order
    if parcel.history:
        parcel.status_text = parcel.history[-1].text
    return added


def _ali_status(parcel: Parcel) -> ParcelStatus:
    ali = [e for e in parcel.history if e.source == ALIEXPRESS]
    if any(e.code == _SIGNED for e in ali):
        return ParcelStatus.DELIVERED
    if ali and ali[-1].code == _AT_PICKUP:
        return ParcelStatus.AT_PICKUP_POINT
    return ParcelStatus.IN_TRANSIT


def _apply_ali_signed(parcel: Parcel) -> None:
    """AliExpress «delivered» counts while the carrier has not said so itself."""
    signed = [e for e in parcel.history if e.source == ALIEXPRESS and e.code == _SIGNED]
    if signed and parcel.status not in _FINAL:
        parcel.status = ParcelStatus.DELIVERED
    if signed and parcel.status is ParcelStatus.DELIVERED and parcel.delivered_at is None:
        parcel.delivered_at = signed[-1].time


def _drop_order(parcels: dict[str, Parcel], order_id: str) -> None:
    """A closed order leaves parcels that no local carrier has; a parcel without orders goes away."""
    for pid in list(parcels):
        parcel = parcels[pid]
        if order_id in parcel.orders and parcel.carrier not in _LOCAL:
            parcel.orders.remove(order_id)
            parcel.items = [item for item in parcel.items if item.order_id != order_id]
            if not parcel.orders:
                del parcels[pid]
