"""Write the synthetic test fixtures (tests/fixtures/aliexpress, tests/fixtures/carriers).

Every value here is invented: orders, items, numbers, dates and places. Only the shape follows the
real AliExpress, Ukrposhta and Nova Poshta answers (documented in docs/aliexpress-api.md). Real dumps
of the owner's accounts stay in the git-ignored tests/fixtures/private/ and never enter git.

    python3 tools/make_fixtures.py
"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent / "tests" / "fixtures"
BODY = "pc_om_list_body_100001"
HEADER_ACTION = "pc_om_list_header_action_100002"


def ms(day: int, hour: int = 12, minute: int = 0, month: int = 11) -> int:
    return int(datetime(2026, month, day, hour, minute, tzinfo=UTC).timestamp() * 1000)


def line(n: int, title: str, sku_text: str, quantity: int = 1) -> dict:
    return {
        "orderLineId": f"80000000000001{n:02d}",
        "productId": f"10050000000000{n:02d}",
        "skuId": f"120000000000000{n:02d}",
        "itemTitle": title,
        "itemImgUrl": f"https://example.invalid/img/{n}.jpg",
        "quantity": quantity,
        "skuAttrs": [{"id": 14, "name": "Color", "text": sku_text, "vid": 193}],
        "itemPriceText": "US $5.00",
    }


def order(n: int, status: int, status_text: str, store: str, lines: list[dict]) -> tuple[str, dict]:
    order_id = f"80000000000000{n:02d}"
    return f"pc_om_list_order_{order_id}", {
        "tag": "pc_om_list_order",
        "type": "pc_om_list_order",
        "fields": {
            "orderId": order_id,
            "statusText": status_text,
            "statusTitle": "Status",
            "orderDateText": "Nov 20, 2026",
            "storeName": store,
            "totalPriceText": "US $10.00",
            "orderLines": lines,
            "utParams": {"args": {"orderId": order_id, "orderStatus": status}},
        },
    }


def page(index: int, has_more: bool, orders: list[tuple[str, dict]]) -> dict:
    blocks = dict(orders)
    blocks[BODY] = {"tag": "pc_om_list_body", "fields": {"hasMore": has_more, "pageIndex": index, "pageSize": 10}}
    blocks[HEADER_ACTION] = {"tag": "pc_om_list_header_action", "fields": {}}
    return {
        "container": {},
        "data": blocks,
        "endpoint": {"mode": "pc", "protocolVersion": "4.0"},
        "global": {},
        "hierarchy": {"root": "pc_om_list_page_100000", "structure": {"pc_om_list_page_100000": list(blocks)}},
        "linkage": {
            "common": {
                "compress": True,
                "queryParams": "REDACTED_BLOB",
                "submitParams": "REDACTED_BLOB",
                "validateParams": "REDACTED_BLOB",
            },
            "signature": "REDACTED_BLOB",
            "request": [HEADER_ACTION, BODY],
            "input": [HEADER_ACTION, BODY],
        },
        "reload": False,
    }


def event(time: int, code: str | None, name: str, desc: str) -> dict:
    out = {"time": time, "trackingName": name, "trackingDetailDesc": desc}
    if code:
        out["trackingPrimaryCode"] = code
        out["trackingSecondCode"] = code
    return out


def tracking(mail_no: str, origin: str, cp_name: str | None, events: list[dict], eta: int, items: list[dict]) -> dict:
    data: dict = {
        "mailNo": mail_no,
        "originMailNo": origin,
        "logisticsCarrierName": "AliExpress Selection Standard",
        "detailList": sorted(events, key=lambda e: e["time"], reverse=True),  # AliExpress sends newest first
        "etaInfo": {"beginEtaTime": eta, "endEtaTime": eta, "etaTimeText": "Dec. 12", "etaSceneCode": "ETA"},
        "packageItemList": items,
    }
    if cp_name:
        data["logisticsCpInfo"] = {"cpName": cp_name, "cpContactPhoneList": "REDACTED"}
    return {"module": {"isTrackingV2": True, "trackingDetailLineList": [data]}}


def package_item(n: int, title: str, count: int = 1) -> dict:
    return {
        "count": count,
        "itemId": int(f"10050000000000{n:02d}"),
        "itemPic": f"https://example.invalid/img/{n}.jpg",
        "itemTitle": title,
        "skuDesc": "Color:Black",
        "skuId": f"120000000000000{n:02d}",
    }


ABROAD_EN = [
    event(ms(20, 8), None, "Package in preparation", "Your package is being prepared"),
    event(ms(20, 10), "AE_GWMS_ACCEPT", "Processing in warehouse", "Your order is being packed"),
    event(ms(21, 9), "AE_GWMS_OUTBOUND", "Preparing to ship", "Package left warehouse."),
    event(ms(22, 7), "AE_SC_INBOUND_SUCCESS", "In transit", "Package received by sorting center of origin."),
    event(ms(23, 15), "AE_CC_EX_SUCCESS", "Export customs clearance completed", "Export customs clearance complete."),
    event(ms(24, 2), "AE_LH_DEPART", "Flight departed", "Package leaving origin country/region."),
    event(ms(27, 18), "AE_TD_TRANS_ARRIVE", "In transit", "Package arrived at transit hub"),
    event(ms(28, 9), "AE_LH_POST_COLLECTION", "In transit", "Accepted for transportation by postal service"),
    event(ms(28, 11, 5), "AE_TD_TRANS_DEPART", "In transit", "Package left transit country/region."),
]
ABROAD_UK = [
    event(ms(20, 8), None, "Замовлення оплачено", "Ваша посилка готується"),
    event(ms(20, 10), "AE_GWMS_ACCEPT", "Обробка на складі", "Ваше замовлення пакується"),
    event(ms(21, 9), "AE_GWMS_OUTBOUND", "Замовлення відправлено", "Виїхало зі складу"),
    event(ms(22, 7), "AE_SC_INBOUND_SUCCESS", "У дорозі", "Обробка в сортувальному центрі країни/регіону відправлення"),
    event(ms(23, 15), "AE_CC_EX_SUCCESS", "Пройдено митне оформлення", "Завершено митне оформлення для експорту"),
    event(ms(24, 2), "AE_LH_DEPART", "У дорозі", "Виїхало з країни/регіону відправлення."),
    event(ms(27, 18), "AE_TD_TRANS_ARRIVE", "У дорозі", "Посилка прибула до транзитного центру"),
    event(ms(28, 9), "AE_LH_POST_COLLECTION", "У дорозі", "Прийнято до перевезення поштовою службою"),
    event(ms(28, 11, 5), "AE_TD_TRANS_DEPART", "У дорозі", "Виїхало з транзитної країни/регіону"),
]


def delivered_events(day: int) -> list[dict]:
    end = datetime(2026, 11, day, 17, 32, tzinfo=UTC)

    def before(days: float) -> int:
        return int((end - timedelta(days=days)).timestamp() * 1000)

    return [
        event(before(10), "AE_GWMS_OUTBOUND", "Preparing to ship", "Package left warehouse."),
        event(before(8), "AE_LH_DEPART", "Flight departed", "Package leaving origin country/region."),
        event(
            before(5),
            "AE_CC_HO_OUT_SUCCESS",
            "Leaving customs",
            "Your package will soon be handed over to the domestic courier company.",
        ),
        event(before(3), "AE_GTMS_SC_ARRIVE", "Domestic transit", "Package arrived at carrier facility"),
        event(before(1), "AE_GTMS_STA_SIGNED", "Ready for pickup", "Package arrived at pick-up point"),
        event(before(0), "AE_GTMS_SIGNED", "Delivered", "Package delivered."),
    ]


def up_event(step: int, date: str, code: str, name: str, place: str, country: str = "УКРАЇНА") -> dict:
    return {
        "barcode": "",
        "step": step,
        "date": date,
        "index": "01001",
        "name": place,
        "event": code,
        "eventName": name,
        "country": country,
        "eventReason": None,
        "eventReason_id": 99,
        "mailType": 16,
        "indexOrder": 1,
        "value": None,
    }


def np_event(date: str, code: str, event_id: str, name: str, settlement: str, division: str = "") -> dict:
    return {
        "event": event_id,
        "event_name": name,
        "event_status": "passed",
        "code": code,
        "date": date,
        "number": "AENM0000000003",
        "division_name": division,
        "settlement_name": settlement,
        "country_code": "UA",
        "operation": "create",
        "parcel_number": "20700000000001",
        "settlement_external_id": "",
        "division_coordinates": {"latitude": None, "longitude": None},
    }


def write(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print("wrote", path.relative_to(ROOT.parent.parent))


def main() -> None:
    ali = ROOT / "aliexpress"
    write(
        ali / "order_list_init.json",
        page(
            1,
            True,
            [
                order(1, 8, "Awaiting delivery", "Tool Store", [line(1, "Паяльник T12", "Black")]),
                order(2, 9, "Completed", "Cable Store", [line(2, "Кабель USB-C", "1 m", quantity=2)]),
                order(3, 9, "Completed", "Case Store", [line(3, "Чохол", "Blue")]),
                order(4, 9, "Completed", "Light Store", [line(4, "Лампа", "White")]),
            ],
        ),
    )
    write(
        ali / "order_list_page2.json",
        page(
            2,
            False,
            [
                order(5, 7, "Awaiting shipment", "Filter Store", [line(5, "Фільтр", "Grey")]),
                order(6, 9, "Completed", "Tool Store", [line(6, "Шуруповерт", "Yellow")]),
            ],
        ),
    )
    soldering = [package_item(1, "Паяльник T12")]
    write(
        ali / "tracking_8000000000000001.json",
        tracking("RC000000002EE", "AP00000000000001", None, ABROAD_EN, ms(12, month=12), soldering),
    )
    write(
        ali / "tracking_uk.json",
        tracking("RC000000002EE", "AP00000000000001", None, ABROAD_UK, ms(12, month=12), soldering),
    )
    # Orders 2 and 3 travel as one parcel: each order's tracking lists only its own items
    for n, title in ((2, "Кабель USB-C"), (3, "Чохол")):
        write(
            ali / f"tracking_80000000000000{n:02d}.json",
            tracking(
                "RK000000001LV",
                "AP00000000000002",
                "Ukrposhta",
                delivered_events(11),
                ms(11, 17, 32),
                [package_item(n, title, count=2 if n == 2 else 1)],
            ),
        )
    write(
        ali / "tracking_8000000000000004.json",
        tracking(
            "AENM0000000003",
            "AP00000000000003",
            "Nova",
            delivered_events(3),
            ms(3, 17, 32),
            [package_item(4, "Лампа")],
        ),
    )
    write(ali / "tracking_8000000000000005.json", {"module": {"trackingDetailLineList": []}})

    carriers = ROOT / "carriers"
    abroad = [
        up_event(1, "2026-11-28T10:19:00", "17100", "Відправлення прийняте ", " ", "ЕСТОНІЯ"),
        up_event(
            2,
            "2026-11-28T10:25:00",
            "27200",
            "Прибуло до міжнародного терміналу країни відправки",
            "ТЕРМІНАЛ",
            "ЕСТОНІЯ",
        ),
        up_event(
            3,
            "2026-11-28T11:05:00",
            "77600",
            "Оброблено на міжнародному терміналі країни відправки",
            "ТЕРМІНАЛ",
            "ЕСТОНІЯ",
        ),
    ]
    for e in abroad:
        e["barcode"] = "RC000000002EE"
    write(carriers / "ukrposhta_1.json", abroad)
    delivered = [
        up_event(1, "2026-11-01T09:00:00", "17100", "Відправлення прийняте", " ", "ЛАТВІЯ"),
        up_event(
            2,
            "2026-11-01T12:00:00",
            "77600",
            "Оброблено на міжнародному терміналі країни відправки",
            "ТЕРМІНАЛ",
            "ЛАТВІЯ",
        ),
        up_event(3, "2026-11-05T08:30:00", "80700", "Передано митниці", "Київ"),
        up_event(4, "2026-11-05T15:10:00", "80800", "Випущено митницею", "Київ"),
        up_event(5, "2026-11-08T06:40:00", "20800", "Виїхало з Логістичного центру", "Київ"),
        up_event(6, "2026-11-10T11:20:00", "21700", "Прибуло до Відділення", "Київ 1"),
        up_event(7, "2026-11-11T17:32:00", "41000", "Вручено Одержувачу", "Київ 1"),
    ]
    for e in delivered:
        e["barcode"] = "RK000000001LV"
    write(carriers / "ukrposhta_2.json", delivered)
    write(
        carriers / "novaposhta_1.json",
        {
            "number": "20700000000001",
            "sender": {"country_code": "CN", "settlement": "Shenzhen"},
            "recipient": {"country_code": "UA", "settlement": "Київ"},
            "scheduled_delivery_date": "2026-11-03T19:00:00.000000Z",
            "payer_type": "Recipient",
            "total_weight": 0.5,
            "tracking": [
                np_event("2026-10-27T22:30:40.000000Z", "80", "FlightDeparted", "Відправлено з аеропорту", "HONG KONG"),
                np_event(
                    "2026-11-01T10:42:00.000000Z",
                    "120",
                    "DeclarationCustomClearanceIsCompleted",
                    "Митне оформлення завершено",
                    "Львів",
                ),
                np_event(
                    "2026-11-01T11:51:00.000000Z",
                    "104",
                    "OrderRedirecting",
                    "Змінено місце доставки",
                    "Львів",
                    "сортувальний центр",
                ),
                np_event(
                    "2026-11-02T18:39:00.000000Z",
                    "7",
                    "ArrivalRecipientWarehouse",
                    "Прибула у відділення 1",
                    "Київ",
                    "відділення 1",
                ),
                np_event(
                    "2026-11-03T16:45:00.000000Z",
                    "8",
                    "ArrivalRecipientPostomat",
                    "Прибула до поштомату 1",
                    "Київ",
                    "поштомат 1",
                ),
                np_event(
                    "2026-11-03T17:32:00.000000Z",
                    "9",
                    "ReceivedWarehouse",
                    "Отримано у поштоматі 1",
                    "Київ",
                    "поштомат 1",
                ),
            ],
            "alternative_numbers": ["AENM0000000003"],
        },
    )


if __name__ == "__main__":
    main()
