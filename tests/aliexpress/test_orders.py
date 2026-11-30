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


def test_parse_init_page() -> None:
    page = parse_order_page(_load("order_list_init.json"))
    assert len(page.orders) == 4 and page.has_more is True and page.page_index == 1
    first = page.orders[0]
    assert first.order_id == "8000000000000001"
    assert first.state is OrderState.SHIPPED and first.status_text == "Awaiting delivery"
    assert first.store == "Tool Store"
    line = first.lines[0]
    assert (line.order_line_id, line.product_id, line.sku_id) == (
        "8000000000000101",
        "1005000000000001",
        "12000000000000001",
    )
    assert (line.title, line.quantity, line.image) == ("Паяльник T12", 1, "https://example.invalid/img/1.jpg")
    assert line.sku == "Color: Black"
    assert [o.state for o in page.orders].count(OrderState.FINISHED) == 3
    assert page.orders[1].lines[0].quantity == 2


def test_parse_page2() -> None:
    page = parse_order_page(_load("order_list_page2.json"))
    assert len(page.orders) == 2 and page.page_index == 2 and page.has_more is False
    assert page.orders[0].state is OrderState.AWAITING_SHIPMENT  # unknown code 7, the text decides


def test_parse_tracking_with_local_carrier() -> None:
    (line,) = parse_tracking(_load("tracking_8000000000000004.json"))
    assert line.mail_no == "AENM0000000003" and line.origin_mail_no == "AP00000000000003"
    assert line.shipping_method == "AliExpress Selection Standard"
    assert line.carrier_hint == "Nova"
    delivered = datetime(2026, 11, 3, 17, 32, tzinfo=UTC)
    assert line.eta == delivered
    assert line.sku_ids == ("12000000000000004",)
    assert [e.time for e in line.events] == sorted(e.time for e in line.events)
    assert line.events[-1].code == "AE_GTMS_SIGNED" and line.events[-1].time == delivered
    assert len(line.events) == 6


def test_parse_tracking_still_abroad() -> None:
    (line,) = parse_tracking(_load("tracking_8000000000000001.json"))
    assert line.mail_no == "RC000000002EE" and line.carrier_hint is None
    assert line.events[-1].code == "AE_TD_TRANS_DEPART"
    assert line.events[-1].time == datetime(2026, 11, 28, 11, 5, tzinfo=UTC)
    assert line.events[0].code == "" and line.events[0].text == "Your package is being prepared"
    assert line.sku_ids == ("12000000000000001",)


def test_parse_tracking_ukrainian_texts() -> None:
    (line,) = parse_tracking(_load("tracking_uk.json"))
    assert line.events[-1].text == "Виїхало з транзитної країни/регіону"


def test_consolidated_parcel_lists_each_orders_items() -> None:
    (a,) = parse_tracking(_load("tracking_8000000000000002.json"))
    (b,) = parse_tracking(_load("tracking_8000000000000003.json"))
    assert a.mail_no == b.mail_no == "RK000000001LV" and a.carrier_hint == "Ukrposhta"
    assert (a.sku_ids, b.sku_ids) == (("12000000000000002",), ("12000000000000003",))


def test_parse_tracking_empty() -> None:
    assert parse_tracking({"module": {"trackingDetailLineList": []}}) == ()
    assert parse_tracking({}) == ()
    assert parse_tracking(_load("tracking_8000000000000005.json")) == ()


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


def test_next_page_request() -> None:
    from custom_components.aliexpress_orders.aliexpress.orders import NEXT_PAGE_PARAMS, next_page_request

    first = _load("order_list_init.json")
    request = next_page_request(first, 2, "UA", "en_US")
    assert set(request) == {"params", "shipToCountry", "_lang"} and request["shipToCountry"] == "UA"
    params = json.loads(request["params"])
    assert params["operator"] == "pc_om_list_body_100001"
    assert json.loads(params["linkage"]) == first["linkage"] and json.loads(params["endpoint"]) == first["endpoint"]
    blocks = json.loads(params["data"])
    assert set(blocks) == {"pc_om_list_body_100001", "pc_om_list_header_action_100002"}
    assert blocks["pc_om_list_body_100001"]["fields"]["pageIndex"] == 2
    assert first["data"]["pc_om_list_body_100001"]["fields"]["pageIndex"] == 1  # the first page is not changed
    assert NEXT_PAGE_PARAMS == {"post": "1", "isSec": "1", "needLogin": "true", "ecode": "1"}


def test_next_page_request_without_body_block() -> None:
    from custom_components.aliexpress_orders.aliexpress.orders import next_page_request

    assert next_page_request({"data": {}}, 2, "UA", "en_US") is None
