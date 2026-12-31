"""Shared test fixtures."""

from __future__ import annotations

import pytest


@pytest.fixture(autouse=True)
def card_goes_to_tmp(tmp_path_factory, monkeypatch):
    """Setting up the integration copies the card to config/www: not into the shared test config."""
    from custom_components.aliexpress_orders import card_files

    www = tmp_path_factory.mktemp("config") / "www"
    monkeypatch.setattr(card_files, "_www_dir", lambda _hass: www)


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    """Let HA load custom_components/aliexpress_orders in tests."""
    yield
