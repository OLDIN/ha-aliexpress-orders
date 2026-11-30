"""The `aliexpress_orders.refresh` action."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant, ServiceCall

from .const import DOMAIN

SERVICE_REFRESH = "refresh"


def async_register_services(hass: HomeAssistant) -> None:
    async def refresh(call: ServiceCall) -> None:
        """Poll carriers now; AliExpress too, unless it was asked less than 10 minutes ago."""
        for entry in hass.config_entries.async_entries(DOMAIN):
            if entry.state is ConfigEntryState.LOADED:
                await entry.runtime_data.async_force_refresh()

    hass.services.async_register(DOMAIN, SERVICE_REFRESH, refresh)
