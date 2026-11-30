"""Which carriers to ask first for a tracking number."""

from __future__ import annotations

from custom_components.aliexpress_orders.carriers.base import guess_carriers
from custom_components.aliexpress_orders.models import Carrier

UP, NP, MEEST = Carrier.UKRPOSHTA, Carrier.NOVAPOSHTA, Carrier.MEEST


def test_guess_carriers() -> None:
    assert guess_carriers("RK000000001LV") == (UP, NP, MEEST)
    assert guess_carriers("RC000000002EE") == (UP, NP, MEEST)
    assert guess_carriers("AENM0000000003") == (NP, UP, MEEST)
    assert guess_carriers("XYZ123") == (UP, NP, MEEST)
    assert guess_carriers(" rk000000001lv ") == (UP, NP, MEEST)


async def test_build_trackers_has_every_ukrainian_carrier(hass) -> None:
    from homeassistant.helpers.aiohttp_client import async_get_clientsession

    from custom_components.aliexpress_orders.carriers import build_trackers

    trackers = build_trackers(async_get_clientsession(hass))
    assert set(trackers) == {UP, NP, MEEST}
    assert all(tracker.carrier is carrier for carrier, tracker in trackers.items())
