"""AliExpress Orders: parcels from the AliExpress account, tracked through Ukrainian carriers."""

from __future__ import annotations

import aiohttp
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.const import EVENT_SERVICE_REGISTERED
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.aiohttp_client import async_create_clientsession, async_get_clientsession
from homeassistant.helpers.typing import ConfigType

from .aliexpress.mtop import MtopClient, parse_cookie_header
from .carriers import build_trackers
from .const import CONF_COOKIE, DOMAIN
from .coordinator import ParcelsCoordinator
from .notify import NOTIFY_DOMAIN, ParcelNotifier
from .push import async_register_push
from .frontend import async_register_frontend
from .services import async_register_services
from .websocket import async_register_websocket
from .store import ParcelStore

type AliExpressOrdersConfigEntry = ConfigEntry[ParcelsCoordinator]

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)
PLATFORMS: list[Platform] = [Platform.SENSOR]


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Things shared by all accounts (WebSocket API, card, services) are registered here."""
    async_register_services(hass)
    async_register_websocket(hass)
    await async_register_frontend(hass)
    notifier = hass.data[DOMAIN] = ParcelNotifier(hass)

    # The «Посилки» topic should exist right away, so the owner can subscribe before the first push.
    # At startup ha-notify-subscriptions may load after us: create the topic once its action appears.
    @callback
    def on_service_registered(event: Event) -> None:
        if event.data["domain"] == NOTIFY_DOMAIN and event.data["service"] == "set_topic":
            hass.async_create_task(notifier.async_ensure_topic(), f"{DOMAIN} parcels topic")

    hass.bus.async_listen(EVENT_SERVICE_REGISTERED, on_service_registered)
    hass.async_create_task(notifier.async_ensure_topic(), f"{DOMAIN} parcels topic")
    return True


async def async_setup_entry(hass: HomeAssistant, entry: AliExpressOrdersConfigEntry) -> bool:
    # Each account gets its own session without a cookie jar: cookies are sent by hand, never shared.
    # Created during entry setup, HA detaches it by itself when the entry unloads (closing it by hand is not allowed).
    session = async_create_clientsession(hass, cookie_jar=aiohttp.DummyCookieJar())
    client = MtopClient(session, parse_cookie_header(entry.data[CONF_COOKIE]))
    coordinator = ParcelsCoordinator(
        hass,
        entry,
        client,
        build_trackers(async_get_clientsession(hass)),
        ParcelStore(hass, entry.entry_id),
        hass.data[DOMAIN],
    )
    client.on_cookies = coordinator.save_cookies
    await coordinator.async_load()
    entry.runtime_data = coordinator
    async_register_push(hass, entry)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    # The first sync makes a dozen spaced-out calls: run it in the background, stored parcels show meanwhile
    entry.async_create_background_task(hass, coordinator.async_refresh(), f"{DOMAIN} first refresh")
    return True


async def async_unload_entry(hass: HomeAssistant, entry: AliExpressOrdersConfigEntry) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
