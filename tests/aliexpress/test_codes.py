"""AliExpress tracking codes: Ukrainian texts and the statuses they imply."""

from __future__ import annotations

import pytest

from custom_components.aliexpress_orders.aliexpress.codes import TRIGGER_CODES, ali_event_text, ali_status
from custom_components.aliexpress_orders.models import ParcelStatus


@pytest.mark.parametrize(
    ("code", "status"),
    [
        ("AE_GTMS_STA_SIGNED", ParcelStatus.AT_PICKUP_POINT),
        ("AE_GTMS_SIGNED", ParcelStatus.DELIVERED),
        ("AE_GTMS_DEL_FAILURE", None),
        ("AE_SC_OUTBOUND", None),
        ("", None),
    ],
)
def test_ali_status(code: str, status: ParcelStatus | None) -> None:
    assert ali_status(code) is status


@pytest.mark.parametrize(
    ("code", "original", "text"),
    [
        ("AE_GTMS_STA_SIGNED", "Arrived", "Прибула в пункт видачі"),
        ("AE_GTMS_SIGNED", "Signed", "Вручено"),
        ("AE_GTMS_DEL_FAILURE", "x", "Змінено на самовивіз"),
        ("AE_CC_HO_OUT_SUCCESS", "x", "Скоро передадуть місцевому перевізнику"),
        ("AE_LH_POST_COLLECTION", "x", "Прийнято поштою"),
        ("AE_GWMS_PACKAGE", "Packed", "Склад AliExpress: Packed"),
        ("AE_SC_OUTBOUND", "Left", "Сортувальний центр: Left"),
        ("AE_CC_EX_START", "Export", "Експортна митниця: Export"),
        ("AE_LH_DEPART", "Flight", "Перевезення до країни призначення: Flight"),
        ("AE_TD_TRANS_ARRIVE", "Transit", "Транзитна країна: Transit"),
        ("AE_NEW", "Raw", "Raw"),
    ],
)
def test_ali_event_text(code: str, original: str, text: str) -> None:
    assert ali_event_text(code, original) == text


def test_prefix_without_original_is_just_the_label() -> None:
    assert ali_event_text("AE_SC_OUTBOUND", "") == "Сортувальний центр"


def test_trigger_codes() -> None:
    assert TRIGGER_CODES == frozenset({"AE_CC_HO_OUT_SUCCESS", "AE_LH_POST_COLLECTION"})


def test_ukrainian_original_wins() -> None:
    assert (
        ali_event_text("AE_SC_OUTBOUND_SUCCESS", "Виїхало із сортувального центру") == "Виїхало із сортувального центру"
    )
    assert ali_event_text("AE_GTMS_SIGNED", "Посилку вручено") == "Посилку вручено"
