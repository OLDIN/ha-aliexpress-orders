"""Parsers against the owner's real (redacted) dumps — only where they exist locally.

`tools/ali_dump.py` and `tools/carrier_dump.py` write them to the git-ignored tests/fixtures/private/;
they never enter git, so in CI these tests are skipped.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from custom_components.aliexpress_orders.aliexpress.orders import parse_order_page, parse_tracking
from custom_components.aliexpress_orders.carriers.novaposhta import parse as parse_np
from custom_components.aliexpress_orders.carriers.ukrposhta import parse as parse_up

PRIVATE = Path(__file__).parent / "fixtures" / "private"
pytestmark = pytest.mark.skipif(not PRIVATE.is_dir(), reason="no local dumps (git-ignored)")


def _files(pattern: str) -> list[Path]:
    return sorted(PRIVATE.glob(pattern))


def test_real_order_pages_parse() -> None:
    for path in _files("aliexpress/order_list_*.json"):
        page = parse_order_page(json.loads(path.read_text()))
        assert page.orders, path.name
        assert all(order.order_id.isdigit() and order.lines for order in page.orders), path.name


def test_real_tracking_parses() -> None:
    for path in _files("aliexpress/tracking_*.json"):
        for line in parse_tracking(json.loads(path.read_text())):
            assert line.mail_no and line.events, path.name
            assert [e.time for e in line.events] == sorted(e.time for e in line.events), path.name


def test_real_carrier_answers_parse() -> None:
    for path in _files("carriers/ukrposhta_*.json"):
        raw = json.loads(path.read_text())
        assert parse_up(raw[0]["barcode"], raw).events, path.name
    for path in _files("carriers/novaposhta_*.json"):
        raw = json.loads(path.read_text())
        assert parse_np(raw["tracking"][0]["number"], raw).events, path.name
