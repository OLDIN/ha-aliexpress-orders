"""Ukrposhta public tracking.

The status table and the return-leg rule are adapted from ha-ukrposhta
(https://github.com/ha-parcel-integrations/ha-ukrposhta, MIT License, ha-parcel-integrations).
Changes: `31300` (redirected at the recipient's request) means on the way, not a problem;
texts are requested in Ukrainian; «registered» and «out for delivery» count as in transit.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

import aiohttp

from ..models import Carrier, ParcelStatus
from .base import CarrierError, CarrierEvent, CarrierResult

UP_URL = "https://www.ukrposhta.ua/status-tracking/0.0.1/statuses"
UP_BEARER = "c3e02b53-3b1d-386e-b676-141ffa054c57"  # the public token of ukrposhta.ua's own tracking page
_KYIV = ZoneInfo("Europe/Kyiv")
_HOME = "УКРАЇНА"
_TIMEOUT = aiohttp.ClientTimeout(total=20)

_IN = ParcelStatus.IN_TRANSIT
STATUS_MAP: dict[str, ParcelStatus] = {
    "10601": _IN,  # registered: for a shipped AliExpress parcel this already means on the way
    "10100": _IN,
    "17100": _IN,  # accepted
    "20700": _IN,
    "20800": _IN,
    "21500": _IN,
    "21600": _IN,  # offices of exchange, outward then inward
    "27200": _IN,
    "77600": _IN,
    "70800": _IN,
    "60700": _IN,
    "67300": _IN,
    "90800": _IN,
    "97700": _IN,
    "2201": _IN,  # accepted by the destination post
    "4006": _IN,  # air transport of the consignment
    "4021": _IN,
    "4024": _IN,
    "4074": _IN,
    "80700": _IN,  # customs: presented, then released
    "82700": _IN,
    "89000": _IN,
    "80800": _IN,
    "82800": _IN,
    "89100": _IN,
    "27900": _IN,  # arrival at the delivery office
    "29500": _IN,  # out for delivery
    "21400": ParcelStatus.AT_PICKUP_POINT,
    "21700": ParcelStatus.AT_PICKUP_POINT,
    "31100": ParcelStatus.PROBLEM,
    "31300": _IN,  # redirected at the recipient's request
    "31400": ParcelStatus.PROBLEM,
    "31200": ParcelStatus.RETURNING,
    "41000": ParcelStatus.DELIVERED,
    "48000": ParcelStatus.DELIVERED,
}
# A refused parcel goes back to the sender; its scans reuse forward codes, including «delivered»
RETURN_OPENING_CODE = "31200"


class UkrposhtaTracker:
    carrier = Carrier.UKRPOSHTA

    def __init__(self, session: aiohttp.ClientSession) -> None:
        self._session = session

    async def track(self, number: str) -> CarrierResult | None:
        try:
            response = await self._session.get(
                UP_URL,
                params={"barcode": number, "lang": "uk"},
                headers={"Authorization": f"Bearer {UP_BEARER}", "Accept": "application/json"},
                timeout=_TIMEOUT,
            )
            async with response:
                if response.status == 404:
                    return None
                if response.status != 200:
                    raise CarrierError(f"Ukrposhta: HTTP {response.status}")
                body = await response.json(content_type=None)
        except (aiohttp.ClientError, TimeoutError, ValueError) as err:
            raise CarrierError(f"Ukrposhta: {type(err).__name__}") from None
        if not isinstance(body, list):
            raise CarrierError("Ukrposhta: unexpected answer")
        if not body:
            return None
        return parse(number, body)


def parse(number: str, raw_events: list[dict[str, Any]]) -> CarrierResult:
    ordered = sorted(raw_events, key=lambda e: (str(e.get("date") or ""), e.get("step") or 0))
    events = tuple(
        CarrierEvent(
            time=datetime.fromisoformat(str(e["date"])).replace(tzinfo=_KYIV),
            code=str(e.get("event") or ""),
            text=str(e.get("eventName") or "").strip(),
            location=_location(e),
        )
        for e in ordered
        if e.get("date")
    )
    return CarrierResult(
        carrier=Carrier.UKRPOSHTA,
        carrier_ref=number,
        status=_status(events),
        events=events,
        location=events[-1].location if events else None,
        eta=None,
    )


def _location(event: dict[str, Any]) -> str | None:
    country = str(event.get("country") or "").strip()
    if country and country.upper() != _HOME:
        return country.title()
    return str(event.get("name") or "").strip() or None


def _status(events: tuple[CarrierEvent, ...]) -> ParcelStatus:
    if any(e.code == RETURN_OPENING_CODE for e in events):
        return ParcelStatus.RETURNING
    for event in reversed(events):  # an unknown code falls back to the last one we know
        if event.code in STATUS_MAP:
            return STATUS_MAP[event.code]
    return ParcelStatus.UNKNOWN
