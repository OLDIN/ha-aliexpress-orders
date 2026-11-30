"""What survives a Home Assistant restart: parcels, their history and the sync bookkeeping."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers.storage import Store

from .const import DOMAIN
from .models import Parcel

STORAGE_VERSION = 1


@dataclass
class StoredState:
    parcels: dict[str, Parcel] = field(default_factory=dict)
    initialized: bool = False  # the first sync is silent: no events and no pushes before it
    last_ali_sync: datetime | None = None
    last_forced_sync: datetime | None = None
    paused_until: datetime | None = None  # AliExpress asked for a captcha
    auth_notified: bool = False  # the «session expired» push was sent for this expiry

    def to_dict(self) -> dict[str, Any]:
        return {
            "parcels": {pid: parcel.to_dict() for pid, parcel in self.parcels.items()},
            "initialized": self.initialized,
            "last_ali_sync": _iso(self.last_ali_sync),
            "last_forced_sync": _iso(self.last_forced_sync),
            "paused_until": _iso(self.paused_until),
            "auth_notified": self.auth_notified,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> StoredState:
        return cls(
            parcels={pid: Parcel.from_dict(raw) for pid, raw in (data.get("parcels") or {}).items()},
            initialized=bool(data.get("initialized")),
            last_ali_sync=_dt(data.get("last_ali_sync")),
            last_forced_sync=_dt(data.get("last_forced_sync")),
            paused_until=_dt(data.get("paused_until")),
            auth_notified=bool(data.get("auth_notified")),
        )


class ParcelStore:
    """One store file per AliExpress account: `.storage/aliexpress_orders.<entry_id>`."""

    def __init__(self, hass: HomeAssistant, entry_id: str) -> None:
        self._store: Store[dict[str, Any]] = Store(hass, STORAGE_VERSION, f"{DOMAIN}.{entry_id}")

    async def async_load(self) -> StoredState:
        data = await self._store.async_load()
        return StoredState.from_dict(data) if data else StoredState()

    async def async_save(self, state: StoredState) -> None:
        await self._store.async_save(state.to_dict())


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value is not None else None


def _dt(value: str | None) -> datetime | None:
    return datetime.fromisoformat(value) if value else None
