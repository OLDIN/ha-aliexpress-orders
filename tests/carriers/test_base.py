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
