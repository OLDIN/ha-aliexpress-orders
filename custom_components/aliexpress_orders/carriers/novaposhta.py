"""Nova Poshta tracking through the public site API (accepts the cross-border `AENM…` numbers).

The status table is adapted from ha-nova-post
(https://github.com/ha-parcel-integrations/ha-nova-post, MIT License, ha-parcel-integrations).
Changes: flight codes 80/81 added; «registered» and «out for delivery» count as in transit;
texts are requested in Ukrainian (`Accept-Language: uk`).
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

import aiohttp

from ..models import Carrier, ParcelStatus
from .base import CarrierError, CarrierEvent, CarrierResult

NP_URL = "https://api.novaposhta.ua/site/v.1.0/shipments/tracking/{number}"
_TIMEOUT = aiohttp.ClientTimeout(total=20)

_IN = ParcelStatus.IN_TRANSIT
_PROBLEM = ParcelStatus.PROBLEM
STATUS_MAP: dict[str, ParcelStatus] = {
    "1": _IN,  # ready to send
    "2": _PROBLEM,  # deleted
    "4": _IN,  # accepted for sending
    "5": _IN,  # sent from the sender's division
    "6": _IN,  # arrived in the recipient's city
    "7": ParcelStatus.AT_PICKUP_POINT,  # arrived at the division
    "8": ParcelStatus.AT_PICKUP_POINT,  # arrived at the parcel locker
    "9": ParcelStatus.DELIVERED,  # received
    "10": ParcelStatus.DELIVERED,
    "11": ParcelStatus.DELIVERED,
    "13": _IN,  # transit sorting centre
    "16": _IN,
    "17": _IN,
    "19": _IN,
    "30": _IN,  # customs terminal
    "31": _IN,
    "80": _IN,  # flight departed
    "81": _IN,  # flight arrived
    "99": _PROBLEM,  # delivery to the parcel locker impossible
    "101": _IN,  # out for delivery
    "102": ParcelStatus.RETURNING,
    "103": ParcelStatus.RETURNING,  # refused
    "104": _IN,  # redirected
    "105": _PROBLEM,  # utilisation
    "106": ParcelStatus.DELIVERED,
    "110": _IN,  # temporary storage
    "111": _PROBLEM,  # failed delivery attempt
    "112": _IN,  # delivery date postponed
    "113": _PROBLEM,  # storage period expired
    "114": _IN,  # customs
    "115": _IN,
    "116": _PROBLEM,
    "117": _PROBLEM,
    "118": _PROBLEM,
    "119": _IN,
    "120": _IN,
    "121": _IN,
    "122": _IN,
    "123": _PROBLEM,  # awaiting information from the recipient
    "125": _IN,
    "126": _IN,
    "127": _IN,
    "128": _IN,
    "130": _PROBLEM,
    "131": ParcelStatus.RETURNING,
    "132": ParcelStatus.RETURNING,
    "133": _PROBLEM,
    "134": _IN,
    "135": _IN,
    "138": _PROBLEM,
    "141": _PROBLEM,
    "144": _PROBLEM,
    "149": _IN,
    "155": _PROBLEM,
    "197": _IN,
    "198": _IN,
    "199": _IN,
    "999": ParcelStatus.UNKNOWN,
}


class NovaPoshtaTracker:
    carrier = Carrier.NOVAPOSHTA

    def __init__(self, session: aiohttp.ClientSession) -> None:
        self._session = session

    async def track(self, number: str) -> CarrierResult | None:
        try:
            response = await self._session.get(
                NP_URL.format(number=number),
                headers={"Accept-Language": "uk", "Accept": "application/json"},
                timeout=_TIMEOUT,
            )
            async with response:
                if response.status == 404:
                    return None
                if response.status != 200:
                    raise CarrierError(f"Nova Poshta: HTTP {response.status}")
                body = await response.json(content_type=None)
        except (aiohttp.ClientError, TimeoutError, ValueError) as err:
            raise CarrierError(f"Nova Poshta: {type(err).__name__}") from None
        if not isinstance(body, dict) or not isinstance(body.get("tracking"), list):
            raise CarrierError("Nova Poshta: unexpected answer")
        if not body["tracking"]:
            return None
        return parse(number, body)


def parse(number: str, body: dict[str, Any]) -> CarrierResult:
    ordered = sorted((e for e in body["tracking"] if e.get("date")), key=lambda e: str(e["date"]))
    events = tuple(
        CarrierEvent(
            time=datetime.fromisoformat(str(e["date"])),
            code=str(e.get("code") or ""),
            text=str(e.get("event_name") or "").strip(),
            location=_location(e),
        )
        for e in ordered
    )
    scheduled = body.get("scheduled_delivery_date")
    return CarrierResult(
        carrier=Carrier.NOVAPOSHTA,
        carrier_ref=str(body.get("number") or number),
        status=_status(events),
        events=events,
        location=events[-1].location if events else None,
        eta=datetime.fromisoformat(scheduled) if scheduled else None,
    )


def _location(event: dict[str, Any]) -> str | None:
    parts = [str(event.get(key) or "").strip() for key in ("division_name", "settlement_name")]
    return ", ".join(part for part in parts if part) or None


def _status(events: tuple[CarrierEvent, ...]) -> ParcelStatus:
    for event in reversed(events):  # an unknown code falls back to the last one we know
        if event.code in STATUS_MAP:
            return STATUS_MAP[event.code]
    return ParcelStatus.UNKNOWN
