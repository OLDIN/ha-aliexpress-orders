"""Redaction of AliExpress and carrier responses before they become test fixtures."""

from __future__ import annotations

import re

from tools.redact import Redactor


def test_tracking_numbers_get_consistent_fakes_of_same_format() -> None:
    r = Redactor()
    out = r.redact({"a": "RK123456785LV", "b": ["RK123456785LV", "AENM0012345678"]})
    assert out["a"] == out["b"][0] != "RK123456785LV"
    assert re.fullmatch(r"RK\d{9}LV", out["a"])
    assert re.fullmatch(r"AENM\d{10}", out["b"][1]) and out["b"][1] != "AENM0012345678"


def test_cainiao_and_np_numbers() -> None:
    r = Redactor()
    out = r.redact({"originMailNo": "AP00123456789012", "number": "20712345678901"})
    assert re.fullmatch(r"AP\d{14}", out["originMailNo"]) and out["originMailNo"] != "AP00123456789012"
    assert re.fullmatch(r"20\d{12}", out["number"]) and out["number"] != "20712345678901"


def test_order_ids_keep_length_and_change() -> None:
    out = Redactor().redact({"orderId": "3051234567891234"})
    assert len(out["orderId"]) == 16 and out["orderId"].isdigit() and out["orderId"] != "3051234567891234"


def test_same_id_in_different_keys_stays_linked() -> None:
    r = Redactor()
    out = r.redact({"orderId": "3051234567891234", "tradeOrderId": "3051234567891234", "productId": "1005001234567"})
    assert out["orderId"] == out["tradeOrderId"]
    assert out["productId"] != "1005001234567" and len(out["productId"]) == 13


def test_personal_fields_and_urls() -> None:
    out = Redactor().redact(
        {
            "receiverName": "Ivan",
            "phone": "+380...",
            "address": {"x": 1},
            "itemImgUrl": "https://ae01.alicdn.com/kf/S1.jpg",
            "storeName": "Shop",
            "itemTitle": "Real thing",
        }
    )
    assert out == {
        "receiverName": "REDACTED",
        "phone": "REDACTED",
        "address": "REDACTED",
        "itemImgUrl": "https://example.invalid/img/1.jpg",
        "storeName": "Store 1",
        "itemTitle": "Item 1",
    }


def test_numbers_inside_free_text() -> None:
    r = Redactor()
    fake = r.redact("RK123456785LV")
    assert r.redact("Parcel RK123456785LV arrived, code 1234567") == f"Parcel {fake} arrived, code 0000000"


def test_times_and_small_numbers_untouched() -> None:
    data = {"time": "1764000000000", "date": "2026-11-03T10:39:00", "quantity": 2, "event": "77600", "t": 1764000000000}
    assert Redactor().redact(data) == data


def test_keys_with_ids_are_redacted_and_stay_distinct() -> None:
    r = Redactor()
    out = r.redact(
        {
            "pc_om_list_order_3051234567891234": {"fields": {"orderId": "3051234567891234"}},
            "pc_om_list_order_3051234567895678": {"fields": {"orderId": "3051234567895678"}},
            "pc_om_list_body_1234567": {"tag": "pc_om_list_body"},
            "pc_om_list_header_7654321": {},
        }
    )
    keys = list(out)
    assert len(keys) == 4 and len(set(keys)) == 4
    first = out[keys[0]]["fields"]["orderId"]
    assert keys[0] == f"pc_om_list_order_{first}"
    assert "3051234567891234" not in str(out) and "1234567" not in str(keys)


def test_detail_urls_are_not_mistaken_for_times() -> None:
    out = Redactor().redact(
        {
            "orderDetailUrl": "https://www.aliexpress.com/p/order/detail.html?orderId=3051234567891234",
            "itemDetailUrl": "//www.aliexpress.com/item/1005001234567890.html",
        }
    )
    assert "3051234567891234" not in str(out) and "1005001234567890" not in str(out)
    assert out["orderDetailUrl"].startswith("https://example.invalid/url/")


def test_time_keys_keep_their_values() -> None:
    data = {
        "beginEtaTime": "1793727132000",
        "etaTimeStamp": "1794427517153",
        "orderDateText": "Nov 20, 2026",
        "timeText": "2026-11-20 10:00",
        "scheduled_delivery_date": "2026-11-03T19:00:00Z",
    }
    assert Redactor().redact(data) == data


def test_media_images_and_item_ids() -> None:
    r = Redactor()
    out = r.redact(
        {
            "itemPic": "https://ae-pic-a1.aliexpress-media.com/kf/S1.jpg_220x220.jpg",
            "itemId": 1005001234567890,
            "skuDesc": "Color:zigbee plug V2",
            "skuAttrs": [{"id": 14, "name": "Color", "text": "MT760PRO Black"}],
        }
    )
    assert out["itemPic"] == "https://example.invalid/img/1.jpg"
    assert isinstance(out["itemId"], int) and out["itemId"] != 1005001234567890 and len(str(out["itemId"])) == 16
    assert out["skuDesc"] == "Option 1"
    assert out["skuAttrs"] == [{"id": 14, "name": "Color", "text": "Option 2"}]


def test_opaque_blobs_are_replaced() -> None:
    data = {
        "queryParams": "^^$$0123456789ABCDEF{$_$}H4sIAAAAAAAAAzEXAMPLEONLY",
        "validateParams": "H4sIAAAAAAAAAzSYNTHETIC",
        "signature": "0123456789abcdef0123456789abcdef",
        "text": "plain words stay",
    }
    out = Redactor().redact(data)
    assert out == {
        "queryParams": "REDACTED_BLOB",
        "validateParams": "REDACTED_BLOB",
        "signature": "REDACTED_BLOB",
        "text": "plain words stay",
    }
