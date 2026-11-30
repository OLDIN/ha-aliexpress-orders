"""WebSocket feed for the card: every account's visible parcels, sent now and after each update."""

from __future__ import annotations

from datetime import datetime
from typing import Any

import voluptuous as vol
from homeassistant.components import websocket_api
from homeassistant.config_entries import SIGNAL_CONFIG_ENTRY_CHANGED, ConfigEntry, ConfigEntryChange, ConfigEntryState
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.util import dt as dt_util

from .const import DOMAIN
from .merge import parcel_title, visible
from .models import Parcel

WS_SUBSCRIBE = f"{DOMAIN}/subscribe"
ORDER_URL = "https://www.aliexpress.com/p/order/detail.html?orderId={order_id}"


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value is not None else None


def _loaded(hass: HomeAssistant) -> list[ConfigEntry]:
    return [e for e in hass.config_entries.async_entries(DOMAIN) if e.state is ConfigEntryState.LOADED]


def parcel_view(parcel: Parcel) -> dict[str, Any]:
    return {
        "id": parcel.id,
        "title": parcel_title(parcel),
        "items": [
            {
                "title": item.title,
                "image": item.image,
                "quantity": item.quantity,
                "sku": item.sku,
                "order_url": ORDER_URL.format(order_id=item.order_id),
            }
            for item in parcel.items
        ],
        "mail_no": parcel.mail_no,
        "carrier": parcel.carrier.value,
        "carrier_since": _iso(parcel.carrier_since),
        "status": parcel.status.value,
        "status_text": parcel.status_text,
        "location": parcel.location,
        "eta": _iso(parcel.eta),
        "delivered_at": _iso(parcel.delivered_at),
        "updated_at": _iso(parcel.updated_at),
        "history": [{"time": e.time.isoformat(), "source": e.source, "text": e.text} for e in parcel.history],
    }


def parcels_view(hass: HomeAssistant, now: datetime) -> dict[str, Any]:
    accounts, parcels = [], []
    for entry in _loaded(hass):
        coordinator = entry.runtime_data
        accounts.append(
            {
                "entry_id": entry.entry_id,
                "title": entry.title,
                "state": coordinator.ali_state,
                "last_sync": _iso(coordinator.state.last_ali_sync),
            }
        )
        parcels += [parcel_view(p) for p in coordinator.state.parcels.values() if visible(p, now)]
    return {"accounts": accounts, "parcels": parcels}


@websocket_api.websocket_command({vol.Required("type"): WS_SUBSCRIBE})
@callback
def ws_subscribe(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    msg_id = msg["id"]
    listeners: list[CALLBACK_TYPE] = []

    @callback
    def push() -> None:
        connection.send_message(websocket_api.event_message(msg_id, parcels_view(hass, dt_util.utcnow())))

    @callback
    def listen() -> None:
        while listeners:
            listeners.pop()()
        listeners.extend(entry.runtime_data.async_add_listener(push) for entry in _loaded(hass))

    @callback
    def on_entry_change(change: ConfigEntryChange, entry: ConfigEntry) -> None:
        if entry.domain == DOMAIN:
            listen()
            push()

    unsub_entries = async_dispatcher_connect(hass, SIGNAL_CONFIG_ENTRY_CHANGED, on_entry_change)

    @callback
    def unsubscribe() -> None:
        unsub_entries()
        while listeners:
            listeners.pop()()

    listen()
    connection.subscriptions[msg_id] = unsubscribe
    connection.send_result(msg_id)
    push()


@callback
def async_register_websocket(hass: HomeAssistant) -> None:
    websocket_api.async_register_command(hass, ws_subscribe)
