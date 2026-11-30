"""AliExpress tracking codes (`trackingPrimaryCode`): Ukrainian texts and the statuses they imply.

Tracking is requested with `_lang: uk_UA`, so AliExpress's own Ukrainian text is kept as it is.
For an English text, only codes whose meaning was seen on real parcels get their own text; families
get a label in front of AliExpress's text; anything else keeps AliExpress's text.
"""

from __future__ import annotations

import re

from ..models import ParcelStatus

_CYRILLIC = re.compile("[А-Яа-яІіЇїЄєҐґ]")

_EXACT_TEXT = {
    "AE_GTMS_STA_SIGNED": "Прибула в пункт видачі",
    "AE_GTMS_SIGNED": "Вручено",
    # Seen with «changed to self-pickup»: a normal reroute to a pickup point, not a problem
    "AE_GTMS_DEL_FAILURE": "Змінено на самовивіз",
    "AE_CC_HO_OUT_SUCCESS": "Скоро передадуть місцевому перевізнику",
    "AE_LH_POST_COLLECTION": "Прийнято поштою",
}

_PREFIX_LABEL = (
    ("AE_GWMS_", "Склад AliExpress"),
    ("AE_SC_", "Сортувальний центр"),
    ("AE_CC_EX_", "Експортна митниця"),
    ("AE_LH_", "Перевезення до країни призначення"),
    ("AE_TD_TRANS_", "Транзитна країна"),
)

_STATUS = {
    "AE_GTMS_STA_SIGNED": ParcelStatus.AT_PICKUP_POINT,
    "AE_GTMS_SIGNED": ParcelStatus.DELIVERED,
}

# The parcel is about to reach a local carrier: look for it there right away
TRIGGER_CODES = frozenset({"AE_CC_HO_OUT_SUCCESS", "AE_LH_POST_COLLECTION"})


def ali_event_text(code: str, original: str) -> str:
    if _CYRILLIC.search(original):
        return original
    if code in _EXACT_TEXT:
        return _EXACT_TEXT[code]
    for prefix, label in _PREFIX_LABEL:
        if code.startswith(prefix):
            return f"{label}: {original}" if original else label
    return original


def ali_status(code: str) -> ParcelStatus | None:
    """The status an AliExpress code proves, or None when it only means «on the way»."""
    return _STATUS.get(code)
