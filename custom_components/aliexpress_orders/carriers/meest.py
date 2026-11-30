"""Meest tracking through the public tracking page (best effort: no real AliExpress parcel seen yet).

The status table and the page check (`chk = md5(salt + number + salt)`) are adapted from ha-meest
(https://github.com/ha-parcel-integrations/ha-meest, MIT License, ha-parcel-integrations).
Changes: «registered» and «out for delivery» count as in transit; Ukrainian texts are preferred.
"""

from __future__ import annotations

import hashlib
import re
from datetime import datetime
from xml.etree import ElementTree
from zoneinfo import ZoneInfo

import aiohttp

from ..models import Carrier, ParcelStatus
from .base import CarrierError, CarrierEvent, CarrierResult

MEEST_PAGE = "https://t.meest-group.com/n/{number}"
MEEST_GET = "https://t.meest-group.com/get.php"
_SALT = re.compile(r"var salt = '([0-9a-f]{32})'")
_OK = "000"
_TIMEOUT = aiohttp.ClientTimeout(total=20)
_KYIV = "Europe/Kyiv"

_IN = ParcelStatus.IN_TRANSIT
_PROBLEM = ParcelStatus.PROBLEM
_RETURNING = ParcelStatus.RETURNING
_PICKUP = ParcelStatus.AT_PICKUP_POINT
STATUS_MAP: dict[str, ParcelStatus] = {
    **dict.fromkeys(("2", "100", "101"), _IN),  # registered
    **dict.fromkeys(("11", "12", "202", "203", "303", "324", "404", "405", "505", "606", "808", "909"), _IN),
    **dict.fromkeys(("1011", "1100", "1213", "1215", "1315", "8081"), _IN),
    **dict.fromkeys(("2000", "2220", "2225", "2226", "2227", "2230", "2232", "2432"), _IN),  # customs
    **dict.fromkeys(("1200", "1214", "1216", "1220"), _PICKUP),
    **dict.fromkeys(("1622", "1724"), ParcelStatus.DELIVERED),
    **dict.fromkeys(("109", "707", "1521", "1825"), _RETURNING),
    **dict.fromkeys(("3", "1620", "1621", "1623", "1624", "1625", "1626", "1627", "1927", "2331", "5051"), _PROBLEM),
}
NON_MOVEMENT_CODES = frozenset({"2533"})  # a correction record, never a status


class MeestTracker:
    carrier = Carrier.MEEST

    def __init__(self, session: aiohttp.ClientSession) -> None:
        self._session = session

    async def track(self, number: str) -> CarrierResult | None:
        try:
            page = await self._session.get(MEEST_PAGE.format(number=number), timeout=_TIMEOUT)
            async with page:
                salt = _SALT.search(await page.text())
            if salt is None:
                raise CarrierError("Meest: no check value on the tracking page")
            chk = hashlib.md5(f"{salt[1]}{number}{salt[1]}".encode()).hexdigest()
            response = await self._session.post(
                MEEST_GET,
                params={"what": "tracking", "test": "", "number": number, "lang": "uk", "ext_track": "", "chk": chk},
                data=b"",
                headers={"Accept": "application/xml, text/xml"},
                timeout=_TIMEOUT,
            )
            async with response:
                if response.status != 200:
                    raise CarrierError(f"Meest: HTTP {response.status}")
                body = await response.read()
        except (aiohttp.ClientError, TimeoutError) as err:
            raise CarrierError(f"Meest: {type(err).__name__}") from None
        try:
            root = ElementTree.fromstring(body)
        except ElementTree.ParseError:
            raise CarrierError("Meest: not XML") from None
        if (root.findtext("errors/code") or "").strip() != _OK:
            raise CarrierError("Meest: error code in the answer")
        rows = [
            {child.tag: (child.text or "").strip() for child in item} for item in root.findall("result_table/items")
        ]
        rows = [row for row in rows if row.get("DateTimeAction")]
        if not rows:
            return None
        return parse(number, rows)


def parse(number: str, rows: list[dict[str, str]]) -> CarrierResult:
    kyiv = ZoneInfo(_KYIV)
    events = tuple(
        CarrierEvent(
            time=datetime.fromisoformat(row["DateTimeAction"]).replace(tzinfo=kyiv),
            code=row.get("StatusCode", ""),
            text=row.get("ActionMessages") or row.get("ActionMessages_EN") or row.get("StatusCode", ""),
            location=row.get("City") or row.get("City_EN") or None,
        )
        for row in sorted(rows, key=lambda r: r["DateTimeAction"])
    )
    return CarrierResult(
        carrier=Carrier.MEEST,
        carrier_ref=number,
        status=_status(events),
        events=events,
        location=events[-1].location,
        eta=None,
    )


def _status(events: tuple[CarrierEvent, ...]) -> ParcelStatus:
    for event in reversed(events):
        if event.code in NON_MOVEMENT_CODES:
            continue
        if event.code in STATUS_MAP:
            return STATUS_MAP[event.code]
    return ParcelStatus.UNKNOWN
