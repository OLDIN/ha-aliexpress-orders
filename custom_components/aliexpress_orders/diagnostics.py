"""Diagnostics without cookies, numbers, items or places: statuses, codes and timings only."""

from __future__ import annotations

from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.core import HomeAssistant

from . import AliExpressOrdersConfigEntry
from .const import CONF_COOKIE, CONF_PUSH_TOKEN, CONF_PUSH_WEBHOOK_ID

TO_REDACT_ENTRY = {CONF_COOKIE, CONF_PUSH_TOKEN, CONF_PUSH_WEBHOOK_ID, "unique_id"}
TO_REDACT_PARCEL = {
    "id",
    "mail_no",
    "origin_mail_no",
    "carrier_ref",
    "orders",
    "order_id",
    "order_line_id",
    "image",
    "title",
    "store",
    "sku",
    "location",
    "text",
    "status_text",
}


async def async_get_config_entry_diagnostics(hass: HomeAssistant, entry: AliExpressOrdersConfigEntry) -> dict[str, Any]:
    coordinator = entry.runtime_data
    state = coordinator.state.to_dict()
    return {
        "entry": async_redact_data(entry.as_dict(), TO_REDACT_ENTRY),
        "ali_state": coordinator.ali_state,
        "sync": {key: value for key, value in state.items() if key != "parcels"},
        "parcels": [
            async_redact_data(parcel.to_dict(), TO_REDACT_PARCEL) for parcel in coordinator.state.parcels.values()
        ],
    }
