"""Setting up and unloading an AliExpress account."""

from __future__ import annotations

from unittest.mock import patch

import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.aliexpress_orders.const import DOMAIN
from custom_components.aliexpress_orders.coordinator import ParcelsCoordinator

SECRET = "_m_h5_tk=secretvalue123_1"  # hygiene: allow (a fake value)


async def test_setup_and_unload(hass: HomeAssistant, caplog: pytest.LogCaptureFixture) -> None:
    entry = MockConfigEntry(domain=DOMAIN, unique_id="1234", data={"cookie": f"a=1; {SECRET}"})  # hygiene: allow
    entry.add_to_hass(hass)
    with patch.object(ParcelsCoordinator, "_async_update_data", return_value={}) as update:
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED
    assert isinstance(entry.runtime_data, ParcelsCoordinator)
    assert update.called  # the first refresh runs in the background
    assert entry.runtime_data.client.on_cookies == entry.runtime_data.save_cookies
    session = entry.runtime_data.client._session
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert entry.state is ConfigEntryState.NOT_LOADED
    assert session.closed  # the account's own session goes away with it
    assert "secretvalue123" not in caplog.text
