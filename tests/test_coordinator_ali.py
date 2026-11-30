"""The coordinator's AliExpress side: pages, which orders get tracked, schedule, captcha, expired session."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.helpers import issue_registry as ir

from custom_components.aliexpress_orders import coordinator as coordinator_module
from homeassistant.util import dt as dt_util

from custom_components.aliexpress_orders.aliexpress.mtop import AliApiError, AliAuthError, AliCaptchaError, gmt_offsets
from custom_components.aliexpress_orders.const import DOMAIN, TRACK_API
from custom_components.aliexpress_orders.models import Carrier
from custom_components.aliexpress_orders.store import ParcelStore

from .coordinator_helpers import FakeClient, make_coordinator, mock_notifier, pages, set_has_more, set_order_status

NOW = datetime(2026, 11, 30, 12, 0, tzinfo=UTC)


@pytest.fixture(autouse=True)
def no_pauses(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    slept: list[float] = []

    async def pause(seconds: float) -> None:
        slept.append(seconds)

    monkeypatch.setattr(coordinator_module, "_pause", pause)
    return slept


async def test_sync_fetches_pages_until_no_unfinished(hass: HomeAssistant) -> None:
    first, second = pages()
    finished_more = set_has_more(set_order_status(second, 9, "Completed"), True)
    client = FakeClient([first, finished_more])
    coordinator, _ = await make_coordinator(hass, client)
    await coordinator.async_sync_aliexpress(NOW)
    list_calls = client.list_calls()
    assert [c[2] for c in list_calls] == ["GET", "POST"]
    assert list_calls[0][1]["_lang"] == "en_US" and list_calls[0][1]["shipToCountry"] == "UA"
    assert list_calls[1][3] == {"post": "1", "isSec": "1", "needLogin": "true", "ecode": "1"}


async def test_sync_stops_at_five_pages(hass: HomeAssistant) -> None:
    first = set_has_more(pages()[0], True)
    client = FakeClient([first] * 7)
    coordinator, _ = await make_coordinator(hass, client)
    await coordinator.async_sync_aliexpress(NOW)
    assert len(client.list_calls()) == 5


async def test_tracking_only_for_needed_orders(hass: HomeAssistant, no_pauses: list[float]) -> None:
    client = FakeClient()
    coordinator, _ = await make_coordinator(hass, client)
    await coordinator.async_sync_aliexpress(NOW)
    assert sorted(client.tracked_orders()) == ["8000000000000001", "8000000000000005"]
    track_call = next(c for c in client.calls if c[0] == TRACK_API)
    assert track_call[1]["_lang"] == "uk_UA"
    assert track_call[1]["timeZone"] == gmt_offsets(dt_util.as_local(NOW))[1]
    assert set(coordinator.data) == {"RC000000002EE", "order:8000000000000005"}
    assert all(seconds == 2.0 for seconds in no_pauses) and len(no_pauses) == len(client.calls) - 1

    parcel = coordinator.data["RC000000002EE"]
    parcel.carrier = Carrier.UKRPOSHTA  # a local carrier has it and AliExpress was asked recently
    client.calls.clear()
    await coordinator.async_sync_aliexpress(NOW + timedelta(hours=3))
    assert client.tracked_orders() == ["8000000000000005"]
    client.calls.clear()
    await coordinator.async_sync_aliexpress(NOW + timedelta(hours=25))
    assert sorted(client.tracked_orders()) == ["8000000000000001", "8000000000000005"]


async def test_sync_respects_interval(hass: HomeAssistant) -> None:
    client = FakeClient()
    coordinator, _ = await make_coordinator(hass, client)
    await coordinator.async_sync_aliexpress(NOW)
    client.calls.clear()
    await coordinator.async_sync_aliexpress(NOW + timedelta(hours=2))
    assert client.list_calls() == []
    await coordinator.async_sync_aliexpress(NOW + timedelta(hours=2), forced=True)
    assert len(client.list_calls()) == 2
    client.calls.clear()
    await coordinator.async_sync_aliexpress(NOW + timedelta(hours=2, minutes=5), forced=True)
    assert client.list_calls() == []
    await coordinator.async_sync_aliexpress(NOW + timedelta(hours=4, minutes=59))
    assert client.list_calls() == []  # 3 hours count from the forced sync
    await coordinator.async_sync_aliexpress(NOW + timedelta(hours=5, minutes=1))
    assert len(client.list_calls()) == 2


async def test_captcha_pauses_and_raises_issue(hass: HomeAssistant) -> None:
    client = FakeClient()
    coordinator, entry = await make_coordinator(hass, client)
    client.error = AliCaptchaError("RGV587_ERROR")
    await coordinator.async_sync_aliexpress(NOW)
    assert coordinator.ali_state == "captcha" and coordinator.state.paused_until == NOW + timedelta(hours=6)
    assert ir.async_get(hass).async_get_issue(DOMAIN, f"captcha_{entry.entry_id}") is not None
    client.error, client.calls = None, []
    await coordinator.async_sync_aliexpress(NOW + timedelta(hours=5), forced=True)
    assert client.calls == []
    await coordinator.async_sync_aliexpress(NOW + timedelta(hours=6, minutes=1))
    assert coordinator.ali_state == "ok"
    assert ir.async_get(hass).async_get_issue(DOMAIN, f"captcha_{entry.entry_id}") is None


async def test_auth_failure_keeps_carriers_and_notifies_once(hass: HomeAssistant) -> None:
    client, notifier = FakeClient(), mock_notifier()
    coordinator, entry = await make_coordinator(hass, client, notifier=notifier)
    await coordinator.async_sync_aliexpress(NOW)
    client.error = AliAuthError("FAIL_SYS_SESSION_EXPIRED")
    await coordinator.async_sync_aliexpress(NOW + timedelta(hours=3))
    await coordinator.async_sync_aliexpress(NOW + timedelta(hours=6))
    assert coordinator.ali_state == "auth_failed"
    assert entry.async_start_reauth.call_count == 1
    assert notifier.async_session_expired.await_count == 1
    assert set(coordinator.data) == {"RC000000002EE", "order:8000000000000005"}  # parcels stay
    await coordinator.async_refresh()  # a full update still succeeds (carriers keep polling)
    assert coordinator.last_update_success
    client.error = None
    coordinator.ali_state = "ok"  # what a reload after reauth gives
    await coordinator.async_sync_aliexpress(NOW + timedelta(hours=9))
    client.error = AliAuthError("FAIL_SYS_SESSION_EXPIRED")
    await coordinator.async_sync_aliexpress(NOW + timedelta(hours=12))
    assert notifier.async_session_expired.await_count == 2


async def test_api_error_is_logged_not_fatal(hass: HomeAssistant, caplog: pytest.LogCaptureFixture) -> None:
    client = FakeClient()
    coordinator, _ = await make_coordinator(hass, client)
    client.error = AliApiError("mtop: TimeoutError")
    assert await coordinator.async_sync_aliexpress(NOW) == []
    assert coordinator.ali_state == "ok" and coordinator.state.last_ali_sync is None
    assert "mtop: TimeoutError" in caplog.text and "abc_1" not in caplog.text


async def test_cookie_changes_persist(hass: HomeAssistant) -> None:
    coordinator, entry = await make_coordinator(hass, FakeClient())
    coordinator.save_cookies({"a": "2", "_m_h5_tk": "new_9"})
    assert entry.data["cookie"] == "a=2; _m_h5_tk=new_9"


async def test_first_sync_marks_initialized_and_saves(hass: HomeAssistant) -> None:
    client = FakeClient()
    coordinator, entry = await make_coordinator(hass, client)
    assert coordinator.state.initialized is False
    await coordinator.async_sync_aliexpress(NOW)
    assert coordinator.state.initialized is True and coordinator.state.last_ali_sync == NOW
    await coordinator.async_save()
    stored = await ParcelStore(hass, entry.entry_id).async_load()
    assert set(stored.parcels) == set(coordinator.data) and stored.initialized is True
    assert stored.parcels["RC000000002EE"] == coordinator.data["RC000000002EE"]
