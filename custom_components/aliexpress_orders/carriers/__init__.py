"""Ukrainian carrier trackers behind one interface."""

from __future__ import annotations

import aiohttp

from ..models import Carrier
from .base import CarrierTracker
from .meest import MeestTracker
from .novaposhta import NovaPoshtaTracker
from .ukrposhta import UkrposhtaTracker


def build_trackers(session: aiohttp.ClientSession) -> dict[Carrier, CarrierTracker]:
    return {
        Carrier.UKRPOSHTA: UkrposhtaTracker(session),
        Carrier.NOVAPOSHTA: NovaPoshtaTracker(session),
        Carrier.MEEST: MeestTracker(session),
    }
