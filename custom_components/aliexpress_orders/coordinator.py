"""One coordinator per AliExpress account: syncs orders, finds and polls carriers, keeps parcels."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Mapping
from datetime import datetime
from typing import Any, Literal, Protocol

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator
from homeassistant.util import dt as dt_util

from .aliexpress.mtop import (
    AliApiError,
    AliAuthError,
    AliCaptchaError,
    cookie_field,
    format_cookie_header,
    gmt_offsets,
    parse_cookie_header,
)
from .aliexpress.orders import NEXT_PAGE_PARAMS, Order, OrderState, next_page_request, parse_order_page, parse_tracking
from .carriers.base import CarrierError, CarrierResult, CarrierTracker, guess_carriers
from .const import (
    ALI_CALL_GAP,
    ALI_SYNC_INTERVAL,
    ALI_TRACKING_RECHECK,
    CAPTCHA_PAUSE,
    CARRIER_CALL_GAP,
    DOMAIN,
    EVENT_HANDED_OVER,
    EVENT_STATUS_CHANGED,
    FORCED_SYNC_MIN,
    LIST_API,
    LIST_APP_KEY,
    LIST_LANG,
    LIST_REFERER,
    MAX_LIST_PAGES,
    PROBE_INTERVAL,
    QUIET_END,
    QUIET_START,
    TRACK_API,
    TRACK_APP_KEY,
    TRACK_LANG,
    TRACK_REFERER,
    UPDATE_INTERVAL,
)
from .merge import ParcelChange, merge_ali, merge_carrier, parcel_title, purge
from .models import Carrier, Parcel, ParcelStatus
from .notify import moments_for
from .store import ParcelStore, StoredState

_LOGGER = logging.getLogger(__name__)
_LOCAL = (Carrier.UKRPOSHTA, Carrier.NOVAPOSHTA, Carrier.MEEST)
_OPEN = (OrderState.SHIPPED, OrderState.AWAITING_SHIPMENT)


class MtopCaller(Protocol):
    async def call(
        self,
        api: str,
        data: dict[str, Any],
        *,
        app_key: str,
        referer: str,
        method: Literal["GET", "POST"] = "GET",
        extra_params: dict[str, str] | None = None,
    ) -> dict[str, Any]: ...

    def replace_cookies(self, cookies: dict[str, str]) -> None: ...


async def _pause(seconds: float) -> None:
    """Space AliExpress calls out (patched away in tests)."""
    await asyncio.sleep(seconds)


class ParcelsCoordinator(DataUpdateCoordinator[dict[str, Parcel]]):
    """Parcels of one AliExpress account."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        client: MtopCaller,
        trackers: Mapping[Carrier, CarrierTracker],
        store: ParcelStore,
        notifier: Any,
    ) -> None:
        super().__init__(
            hass, _LOGGER, config_entry=entry, name=f"{DOMAIN} {entry.title}", update_interval=UPDATE_INTERVAL
        )
        self.client = client
        self.trackers = trackers
        self.notifier = notifier
        self._store = store
        self.state = StoredState()
        self.ali_state: Literal["ok", "auth_failed", "captcha"] = "ok"
        self._forced = False
        self.last_push: datetime | None = None  # the last cookies the extension sent
        self.data = self.state.parcels

    async def async_load(self) -> None:
        self.state = await self._store.async_load()
        self.data = self.state.parcels

    async def async_save(self) -> None:
        await self._store.async_save(self.state)

    def save_cookies(self, jar: dict[str, str]) -> None:
        """Keep the cookies AliExpress refreshes, so the session lives on (no reload)."""
        assert self.config_entry is not None
        data = {**self.config_entry.data, "cookie": format_cookie_header(jar)}
        self.hass.config_entries.async_update_entry(self.config_entry, data=data)

    async def async_force_refresh(self) -> None:
        """An update now: carriers always, AliExpress unless it was forced less than 10 minutes ago."""
        self._forced = True
        try:
            await self.async_refresh()
        finally:
            self._forced = False

    async def _async_update_data(self) -> dict[str, Parcel]:
        now = dt_util.utcnow()
        announce = self.state.initialized  # the first sync is silent
        changes = await self.async_sync_aliexpress(now, forced=self._forced)
        changes += await self.async_poll_carriers(now)
        purge(self.state.parcels, now)
        if self.notifier is not None:
            await self.notifier.async_ensure_topic()
        if announce:
            self._fire_events(changes)
            await self._notify(changes)
        await self.async_save()
        return self.state.parcels

    async def async_poll_carriers(self, now: datetime) -> list[ParcelChange]:
        """Track parcels at their carrier, and look for the carrier of parcels nobody knows yet."""
        if QUIET_START <= dt_util.as_local(now).time() < QUIET_END:
            return []
        changes: list[ParcelChange] = []
        asked = False
        for parcel in list(self.state.parcels.values()):
            if parcel.mail_no is None or parcel.status is ParcelStatus.DELIVERED:
                continue
            if parcel.carrier in _LOCAL:
                candidates: tuple[Carrier, ...] = (parcel.carrier,)
            elif parcel.probe_now or parcel.last_probe is None or now - parcel.last_probe >= PROBE_INTERVAL:
                candidates = _candidates(parcel)
            else:
                continue
            found: CarrierResult | None = None
            failed = False
            for carrier in candidates:
                tracker = self.trackers.get(carrier)
                if tracker is None:
                    continue
                if asked:
                    await _pause(CARRIER_CALL_GAP)
                asked = True
                try:
                    found = await tracker.track(parcel.mail_no)
                except CarrierError as err:
                    _LOGGER.warning("%s", err)
                    failed = True
                    continue
                if found is not None:
                    break
            if found is not None:
                if change := merge_carrier(parcel, found, now):
                    changes.append(change)
            elif not failed and parcel.carrier not in _LOCAL:
                parcel.last_probe, parcel.probe_now = now, False  # nobody knows it yet: ask again later
        return changes

    async def _notify(self, changes: list[ParcelChange]) -> None:
        if self.notifier is None:
            return
        for change in changes:
            parcel = self.state.parcels.get(change.parcel_id)
            for moment in moments_for(change) if parcel is not None else []:
                await self.notifier.async_parcel_moment(parcel, moment)

    def _fire_events(self, changes: list[ParcelChange]) -> None:
        for change in changes:
            parcel = self.state.parcels.get(change.parcel_id)
            if parcel is None:
                continue
            title = parcel_title(parcel)
            if change.handed_over:
                self.hass.bus.async_fire(
                    EVENT_HANDED_OVER,
                    {
                        "parcel_id": parcel.id,
                        "carrier": parcel.carrier.value,
                        "carrier_ref": parcel.carrier_ref,
                        "title": title,
                    },
                )
            if change.old_status is not change.new_status:
                self.hass.bus.async_fire(
                    EVENT_STATUS_CHANGED,
                    {
                        "parcel_id": parcel.id,
                        "old_status": change.old_status.value if change.old_status else None,
                        "new_status": change.new_status.value,
                        "carrier": parcel.carrier.value,
                        "title": title,
                    },
                )

    async def async_sync_aliexpress(self, now: datetime, *, forced: bool = False) -> list[ParcelChange]:
        """Sync orders and tracking when due; AliExpress trouble never stops the rest of the update."""
        if self.ali_state == "auth_failed":
            return []
        if self.state.paused_until is not None and now < self.state.paused_until:
            return []
        last = self.state.last_ali_sync
        due = last is None or now - last >= ALI_SYNC_INTERVAL
        if forced and (self.state.last_forced_sync is None or now - self.state.last_forced_sync >= FORCED_SYNC_MIN):
            due = True
            self.state.last_forced_sync = now
        if not due:
            return []
        try:
            orders, tracking = await self._fetch(now)
        except AliAuthError:
            await self._session_expired()
            return []
        except AliCaptchaError:
            self.pause_for_captcha(now)
            return []
        except AliApiError as err:
            _LOGGER.warning("AliExpress sync failed: %s", err)
            return []
        changes = merge_ali(self.state.parcels, orders, tracking, now)
        self.state.last_ali_sync = now
        self.state.initialized = True
        self.state.auth_notified = False
        self.state.paused_until = None
        ir.async_delete_issue(self.hass, DOMAIN, self._captcha_issue)
        self.ali_state = "ok"
        self.data = self.state.parcels
        return changes

    async def _fetch(self, now: datetime) -> tuple[list[Order], dict[str, tuple]]:
        assert self.config_entry is not None
        jar = parse_cookie_header(self.config_entry.data["cookie"])
        region = cookie_field(jar, "aep_usuc_f", "region") or "UA"
        tz_list, tz_track = gmt_offsets(dt_util.as_local(now))
        data = await self.client.call(
            LIST_API,
            {
                "statusTab": None,
                "renderType": "init",
                "clientPlatform": "pc",
                "shipToCountry": region,
                "_lang": LIST_LANG,
                "timeZone": tz_list,
            },
            app_key=LIST_APP_KEY,
            referer=LIST_REFERER,
        )
        page = parse_order_page(data)
        orders = list(page.orders)
        fetched = 1
        while page.has_more and fetched < MAX_LIST_PAGES and any(o.state in _OPEN for o in page.orders):
            request = next_page_request(data, fetched + 1, region, LIST_LANG)
            if request is None:
                break
            await _pause(ALI_CALL_GAP)
            data = await self.client.call(
                LIST_API,
                request,
                app_key=LIST_APP_KEY,
                referer=LIST_REFERER,
                method="POST",
                extra_params=NEXT_PAGE_PARAMS,
            )
            page = parse_order_page(data)
            known = {o.order_id for o in orders}
            orders += [o for o in page.orders if o.order_id not in known]
            fetched += 1

        tracking: dict[str, tuple] = {}
        for order in orders:
            if not self._needs_tracking(order, now):
                continue
            await _pause(ALI_CALL_GAP)
            answer = await self.client.call(
                TRACK_API,
                {
                    "tradeOrderId": order.order_id,
                    "tradeOrderLineId": "",
                    "terminalType": "PC",
                    "needPageDisplayInfo": True,
                    "timeZone": tz_track,
                    "_lang": TRACK_LANG,
                    "_currency": "USD",
                },
                app_key=TRACK_APP_KEY,
                referer=TRACK_REFERER,
            )
            tracking[order.order_id] = parse_tracking(answer)
        return orders, tracking

    def _needs_tracking(self, order: Order, now: datetime) -> bool:
        """Open orders whose parcels no local carrier has yet, or that AliExpress was not asked about for a day."""
        if order.state not in _OPEN:
            return False
        parcels = [p for p in self.state.parcels.values() if order.order_id in p.orders]
        if not parcels or any(p.carrier not in _LOCAL for p in parcels):
            return True
        return any(p.last_ali_tracking is None or now - p.last_ali_tracking >= ALI_TRACKING_RECHECK for p in parcels)

    async def _session_expired(self) -> None:
        assert self.config_entry is not None
        self.ali_state = "auth_failed"
        self.config_entry.async_start_reauth(self.hass)
        if not self.state.auth_notified:
            self.state.auth_notified = True
            if self.notifier is not None:
                await self.notifier.async_session_expired()

    def pause_for_captcha(self, now: datetime) -> None:
        if self.ali_state != "auth_failed":  # an expired session stays expired
            self.ali_state = "captcha"
        self.state.paused_until = now + CAPTCHA_PAUSE
        ir.async_create_issue(
            self.hass,
            DOMAIN,
            self._captcha_issue,
            is_fixable=False,
            severity=ir.IssueSeverity.WARNING,
            translation_key="captcha",
        )
        _LOGGER.warning("AliExpress asks for a captcha: no AliExpress requests until %s", self.state.paused_until)

    @property
    def _captcha_issue(self) -> str:
        assert self.config_entry is not None
        return f"captcha_{self.config_entry.entry_id}"


_HINTS = (
    ("ukrposhta", Carrier.UKRPOSHTA),
    ("укрпошт", Carrier.UKRPOSHTA),
    ("nova", Carrier.NOVAPOSHTA),
    ("нова", Carrier.NOVAPOSHTA),
    ("meest", Carrier.MEEST),
)


def _candidates(parcel: Parcel) -> tuple[Carrier, ...]:
    """The carrier AliExpress names first, then the order the number's format suggests."""
    assert parcel.mail_no is not None
    hint = (parcel.carrier_hint or "").lower()
    named = [carrier for word, carrier in _HINTS if word in hint]
    return tuple(dict.fromkeys([*named, *guess_carriers(parcel.mail_no)]))
