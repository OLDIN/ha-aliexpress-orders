"""Parse the AliExpress order list (ultron blocks) and tracking (`mtop.ae.ld.querydetail`) responses.

Shapes and facts are recorded in tests/fixtures/aliexpress/README.md.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

_ORDER_PREFIX = "pc_om_list_order_"
_BODY_TAG = "pc_om_list_body"
_HEADER_ACTION_TAG = "pc_om_list_header_action"
# Query parameters of the «more orders» request, as the orders page sends them
NEXT_PAGE_PARAMS = {"post": "1", "isSec": "1", "needLogin": "true", "ecode": "1"}


class OrderState(StrEnum):
    UNPAID = "unpaid"
    AWAITING_SHIPMENT = "awaiting_shipment"
    SHIPPED = "shipped"
    FINISHED = "finished"
    CLOSED = "closed"


@dataclass(frozen=True)
class OrderLine:
    order_line_id: str
    title: str
    image: str | None
    quantity: int
    sku: str | None
    product_id: str | None
    sku_id: str | None


@dataclass(frozen=True)
class Order:
    order_id: str
    state: OrderState
    status_text: str
    store: str | None
    lines: tuple[OrderLine, ...]


@dataclass(frozen=True)
class OrderPage:
    orders: tuple[Order, ...]
    has_more: bool
    page_index: int


@dataclass(frozen=True)
class AliEvent:
    time: datetime
    code: str  # "" for the few events AliExpress sends without a code
    text: str


@dataclass(frozen=True)
class TrackingLine:
    mail_no: str | None
    origin_mail_no: str | None
    shipping_method: str | None  # «AliExpress Selection Standard»: the shipping method, not the carrier
    carrier_hint: str | None  # the local carrier as AliExpress names it («Ukrposhta», «Nova»), once known
    events: tuple[AliEvent, ...]  # oldest first
    eta: datetime | None
    sku_ids: tuple[str, ...] | None  # which order lines travel in this package; None when not given


# utParams.args.orderStatus values seen on real orders
_STATE_BY_CODE = {"8": OrderState.SHIPPED, "9": OrderState.FINISHED}
# The list is requested in English, so the status text is a stable second hint
_STATE_BY_TEXT = {
    "awaiting payment": OrderState.UNPAID,
    "payment pending": OrderState.UNPAID,
    "awaiting shipment": OrderState.AWAITING_SHIPMENT,
    "awaiting dispatch": OrderState.AWAITING_SHIPMENT,
    "to ship": OrderState.AWAITING_SHIPMENT,
    "awaiting delivery": OrderState.SHIPPED,
    "shipped": OrderState.SHIPPED,
    "completed": OrderState.FINISHED,
    "finished": OrderState.FINISHED,
    "closed": OrderState.CLOSED,
    "cancelled": OrderState.CLOSED,
    "canceled": OrderState.CLOSED,
}


def order_state(raw_status: str, status_text: str = "") -> OrderState:
    """The order's state; anything unknown counts as shipped, so it is tracked rather than hidden."""
    if raw_status in _STATE_BY_CODE:
        return _STATE_BY_CODE[raw_status]
    return _STATE_BY_TEXT.get(status_text.strip().lower(), OrderState.SHIPPED)


def parse_order_page(data: dict[str, Any]) -> OrderPage:
    blocks = data.get("data") or {}
    orders = tuple(
        _order(block["fields"])
        for key, block in blocks.items()
        if key.startswith(_ORDER_PREFIX) and isinstance(block, dict) and isinstance(block.get("fields"), dict)
    )
    body = next(
        (b.get("fields") or {} for b in blocks.values() if isinstance(b, dict) and b.get("tag") == _BODY_TAG), {}
    )
    return OrderPage(orders=orders, has_more=bool(body.get("hasMore")), page_index=int(body.get("pageIndex") or 1))


def parse_tracking(data: dict[str, Any]) -> tuple[TrackingLine, ...]:
    lines = ((data.get("module") or {}).get("trackingDetailLineList")) or []
    return tuple(_tracking_line(line) for line in lines if isinstance(line, dict))


def _order(fields: dict[str, Any]) -> Order:
    args = (fields.get("utParams") or {}).get("args") or {}
    status_text = str(fields.get("statusText") or "")
    return Order(
        order_id=str(fields.get("orderId")),
        state=order_state(str(args.get("orderStatus") or ""), status_text),
        status_text=status_text,
        store=fields.get("storeName") or None,
        lines=tuple(_line(line) for line in fields.get("orderLines") or [] if isinstance(line, dict)),
    )


def _line(line: dict[str, Any]) -> OrderLine:
    attrs = [a for a in line.get("skuAttrs") or [] if isinstance(a, dict) and a.get("text")]
    sku = ", ".join(f"{a['name']}: {a['text']}" if a.get("name") else str(a["text"]) for a in attrs)
    return OrderLine(
        order_line_id=str(line.get("orderLineId") or ""),
        title=str(line.get("itemTitle") or ""),
        image=line.get("itemImgUrl") or None,
        quantity=int(line.get("quantity") or 1),
        sku=sku or None,
        product_id=_str_or_none(line.get("productId")),
        sku_id=_str_or_none(line.get("skuId")),
    )


def _tracking_line(line: dict[str, Any]) -> TrackingLine:
    events = sorted(
        (
            AliEvent(
                time=_from_ms(d["time"]),
                code=str(d.get("trackingPrimaryCode") or ""),
                text=str(d.get("trackingDetailDesc") or d.get("trackingName") or ""),
            )
            for d in line.get("detailList") or []
            if isinstance(d, dict) and d.get("time")
        ),
        key=lambda e: e.time,
    )
    eta = (line.get("etaInfo") or {}).get("endEtaTime")
    skus = [str(p["skuId"]) for p in line.get("packageItemList") or [] if isinstance(p, dict) and p.get("skuId")]
    return TrackingLine(
        mail_no=line.get("mailNo") or None,
        origin_mail_no=line.get("originMailNo") or None,
        shipping_method=line.get("logisticsCarrierName") or None,
        carrier_hint=((line.get("logisticsCpInfo") or {}).get("cpName")) or None,
        events=tuple(events),
        eta=_from_ms(eta) if eta else None,
        sku_ids=tuple(dict.fromkeys(skus)) or None,
    )


def _from_ms(value: Any) -> datetime:
    return datetime.fromtimestamp(int(value) / 1000, tz=UTC)


def _str_or_none(value: Any) -> str | None:
    return str(value) if value not in (None, "") else None


def next_page_request(data: dict[str, Any], page_index: int, region: str, lang: str) -> dict[str, Any] | None:
    """The data of the POST that loads page `page_index`, built from the previous page (docs/aliexpress-api.md)."""
    blocks = data.get("data") or {}
    body = _block_name(blocks, _BODY_TAG)
    header = _block_name(blocks, _HEADER_ACTION_TAG)
    if body is None or header is None:
        return None
    request_blocks = {body: json.loads(_compact(blocks[body])), header: json.loads(_compact(blocks[header]))}
    request_blocks[body].setdefault("fields", {})["pageIndex"] = page_index
    params = {
        "data": _compact(request_blocks),
        "linkage": _compact(data.get("linkage")),
        "hierarchy": _compact(data.get("hierarchy")),
        "endpoint": _compact(data.get("endpoint")),
        "operator": body,
    }
    return {"params": _compact(params), "shipToCountry": region, "_lang": lang}


def _block_name(blocks: dict[str, Any], tag: str) -> str | None:
    return next((name for name, block in blocks.items() if isinstance(block, dict) and block.get("tag") == tag), None)


def _compact(value: Any) -> str:
    return json.dumps(value, separators=(",", ":"), ensure_ascii=False)
