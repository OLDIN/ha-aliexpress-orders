"""A fake AliExpress client and a coordinator factory for coordinator tests (synthetic fixtures only)."""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, MagicMock

from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.aliexpress_orders.const import DOMAIN, LIST_API, TRACK_API
from custom_components.aliexpress_orders.coordinator import ParcelsCoordinator
from custom_components.aliexpress_orders.store import ParcelStore

FIXTURES = Path(__file__).parent / "fixtures" / "aliexpress"
COOKIE = "a=1; _m_h5_tk=abc_1; aep_usuc_f=site=glo&region=UA&b_locale=en_US"


def load(name: str) -> dict[str, Any]:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def pages() -> list[dict[str, Any]]:
    return [load("order_list_init.json"), load("order_list_page2.json")]


def tracking() -> dict[str, dict[str, Any]]:
    return {path.stem.split("_")[1]: load(path.name) for path in FIXTURES.glob("tracking_8*.json")}


def set_order_status(page: dict[str, Any], status: int, text: str) -> dict[str, Any]:
    page = copy.deepcopy(page)
    for key, block in page["data"].items():
        if key.startswith("pc_om_list_order_"):
            block["fields"]["utParams"]["args"]["orderStatus"] = status
            block["fields"]["statusText"] = text
    return page


def set_has_more(page: dict[str, Any], has_more: bool) -> dict[str, Any]:
    page = copy.deepcopy(page)
    for block in page["data"].values():
        if block.get("tag") == "pc_om_list_body":
            block["fields"]["hasMore"] = has_more
    return page


class FakeClient:
    """Answers like AliExpress from fixtures; records every call; can raise instead."""

    def __init__(self, list_pages: list[dict[str, Any]] | None = None, tracks: dict | None = None) -> None:
        self.pages = list_pages if list_pages is not None else pages()
        self.tracks = tracks if tracks is not None else tracking()
        self.calls: list[tuple[str, dict[str, Any], str, dict[str, str] | None]] = []
        self.error: Exception | None = None
        self.on_cookies = None

    def list_calls(self) -> list[tuple]:
        return [c for c in self.calls if c[0] == LIST_API]

    def tracked_orders(self) -> list[str]:
        return [c[1]["tradeOrderId"] for c in self.calls if c[0] == TRACK_API]

    async def call(self, api, data, *, app_key, referer, method="GET", extra_params=None):
        self.calls.append((api, data, method, extra_params))
        if self.error is not None:
            raise self.error
        if api == LIST_API:
            if method == "GET":
                return copy.deepcopy(self.pages[0])
            blocks = json.loads(json.loads(data["params"])["data"])
            index = next(b["fields"]["pageIndex"] for b in blocks.values() if "pageIndex" in b.get("fields", {}))
            return copy.deepcopy(self.pages[min(index, len(self.pages)) - 1])
        return copy.deepcopy(self.tracks.get(data["tradeOrderId"], {"module": {"trackingDetailLineList": []}}))


async def make_coordinator(
    hass: HomeAssistant, client: FakeClient, trackers: dict | None = None, notifier: Any = None
) -> tuple[ParcelsCoordinator, MockConfigEntry]:
    entry = MockConfigEntry(domain=DOMAIN, data={"cookie": COOKIE}, title="AliExpress")
    entry.add_to_hass(hass)
    entry.async_start_reauth = MagicMock()
    coordinator = ParcelsCoordinator(hass, entry, client, trackers or {}, ParcelStore(hass, entry.entry_id), notifier)
    await coordinator.async_load()
    return coordinator, entry


def mock_notifier() -> MagicMock:
    notifier = MagicMock()
    notifier.async_session_expired = AsyncMock()
    notifier.async_parcel_moment = AsyncMock()
    notifier.async_ensure_topic = AsyncMock()
    return notifier
