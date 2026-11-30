"""What every carrier tracker returns, and which carriers to ask first for a number."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

from ..models import Carrier, ParcelStatus

_S10 = re.compile(r"^[A-Z]{2}\d{9}[A-Z]{2}$")


@dataclass(frozen=True)
class CarrierEvent:
    time: datetime
    code: str
    text: str
    location: str | None


@dataclass(frozen=True)
class CarrierResult:
    carrier: Carrier
    carrier_ref: str  # the number at the carrier: the Nova Poshta waybill, or the S10 number for Ukrposhta
    status: ParcelStatus
    events: tuple[CarrierEvent, ...]  # oldest first
    location: str | None
    eta: datetime | None


class CarrierError(Exception):
    """The carrier could not answer (network, server error, unexpected answer). Not «not found»."""


class CarrierTracker(Protocol):
    carrier: Carrier

    async def track(self, number: str) -> CarrierResult | None:
        """The parcel at this carrier, or None when the carrier does not know the number."""
        ...


def guess_carriers(number: str) -> tuple[Carrier, ...]:
    """Carriers in the order to ask them: the number's format hints at the likely one."""
    number = number.strip().upper()
    if number.startswith("AENM"):
        return (Carrier.NOVAPOSHTA, Carrier.UKRPOSHTA, Carrier.MEEST)
    return (Carrier.UKRPOSHTA, Carrier.NOVAPOSHTA, Carrier.MEEST)
