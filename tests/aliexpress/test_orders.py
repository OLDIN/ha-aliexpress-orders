"""AliExpress order list and tracking parsers, on the redacted real responses."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from custom_components.aliexpress_orders.aliexpress.orders import (
    OrderState,
    order_state,
    parse_order_page,
    parse_tracking,
)

FIXTURES = Path(__file__).parent.parent / "fixtures" / "aliexpress"


def _load(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def _ms(value: int) -> datetime:
    return datetime.fromtimestamp(value / 1000, tz=UTC)


def test_parse_init_page() -> None:
    page = parse_order_page(_load("order_list_init.json"))
    assert len(page.orders) == 10 and page.has_more is True and page.page_index == 1
    first = page.orders[0]
    assert first.order_id == "9000000000000002"
    assert first.state is OrderState.SHIPPED and first.status_text == "Awaiting delivery"
    assert first.store == "Store 1"
    line = first.lines[0]
    assert (line.order_line_id, line.product_id, line.sku_id) == (
        "9000000000000003",
        "9000000000000004",
        "90000000000000005",
    )
    assert (line.title, line.quantity, line.image) == ("Item 1", 1, "https://example.invalid/img/1.jpg")
    assert line.sku == "Color: Option 1"
    assert [o.state for o in page.orders].count(OrderState.FINISHED) == 9


def test_parse_page2() -> None:
    page = parse_order_page(_load("order_list_page2.json"))
    assert len(page.orders) == 10 and page.page_index == 2 and page.has_more is True
    assert {o.order_id for o in page.orders}.isdisjoint(
        {o.order_id for o in parse_order_page(_load("order_list_init.json")).orders}
    )


def test_parse_tracking_with_local_carrier() -> None:
    (line,) = parse_tracking(_load("tracking_3.json"))
    assert line.mail_no == "AENM9000000116" and line.origin_mail_no == "AP90000000000117"
    assert line.shipping_method == "AliExpress Selection Standard"
    assert line.carrier_hint == "Nova"
    assert line.eta == _ms(1793727132000)
    assert line.sku_ids == ("90000000000000015",)
    assert [e.time for e in line.events] == sorted(e.time for e in line.events)
    assert line.events[-1].code == "AE_GTMS_SIGNED" and line.events[-1].time == _ms(1793727132000)
    assert len(line.events) == 27 and sum(1 for e in line.events if e.code == "") == 2


def test_parse_tracking_still_abroad() -> None:
    (line,) = parse_tracking(_load("tracking_1.json"))
    assert line.mail_no == "RC900000110EE" and line.carrier_hint is None
    assert line.events[-1].code == "AE_TD_TRANS_DEPART" and line.events[-1].time == _ms(1795856700000)
    assert line.sku_ids == ("90000000000000005",)  # two package entries of the same sku


def test_parse_tracking_ukrainian_texts() -> None:
    (line,) = parse_tracking(_load("tracking_uk.json"))
    assert line.events[-1].text == "Виїхало з транзитної країни/регіону"


def test_parse_tracking_empty() -> None:
    assert parse_tracking({"module": {"trackingDetailLineList": []}}) == ()
    assert parse_tracking({}) == ()


@pytest.mark.parametrize(
    ("raw", "text", "state"),
    [
        ("8", "Awaiting delivery", OrderState.SHIPPED),
        ("9", "Completed", OrderState.FINISHED),
        ("", "Awaiting payment", OrderState.UNPAID),
        ("", "Awaiting shipment", OrderState.AWAITING_SHIPMENT),
        ("", "Closed", OrderState.CLOSED),
        ("", "Cancelled", OrderState.CLOSED),
        ("SOMETHING_NEW", "", OrderState.SHIPPED),
    ],
)
def test_order_state(raw: str, text: str, state: OrderState) -> None:
    assert order_state(raw, text) is state
