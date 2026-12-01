"""Pushes about parcels through ha-notify-subscriptions (topic «Посилки», off by default: the owner subscribes).

The topic is created once per Home Assistant and never touched again, so access limits the owner sets on it
later (private topics in ha-notify-subscriptions) are not overwritten. Without ha-notify-subscriptions
there are no pushes, only the events.
"""

from __future__ import annotations

import logging
from typing import Any, Literal

from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.storage import Store

from .const import DOMAIN
from .merge import ParcelChange, parcel_title
from .models import Carrier, Parcel, ParcelStatus

_LOGGER = logging.getLogger(__name__)

NOTIFY_DOMAIN = "notify_subscriptions"
TOPIC_ID = "parcels"
TOPIC = {"id": TOPIC_ID, "name": "Посилки", "icon": "mdi:package-variant-closed", "default_mode": "off"}

Moment = Literal["handed_over", "at_pickup_point", "problem"]

_IN = {Carrier.UKRPOSHTA: "Укрпошті", Carrier.NOVAPOSHTA: "Новій пошті", Carrier.MEEST: "Meest"}
_REDIRECT_HINT = "\nМожна переадресувати на поштомат у застосунку Укрпошти."
SESSION_TITLE = "AliExpress: сесія закінчилась"
SESSION_MESSAGE = "Встав cookies заново: Налаштування → Пристрої та служби → AliExpress Orders."


def moments_for(change: ParcelChange) -> list[Moment]:
    moments: list[Moment] = []
    if change.handed_over:
        moments.append("handed_over")
    if change.new_status is not change.old_status:
        if change.new_status is ParcelStatus.AT_PICKUP_POINT:
            moments.append("at_pickup_point")
        elif change.new_status in (ParcelStatus.PROBLEM, ParcelStatus.RETURNING):
            moments.append("problem")
    return moments


def message_for(parcel: Parcel, moment: Moment) -> tuple[str, str]:
    title = parcel_title(parcel)
    if moment == "handed_over":
        hint = _REDIRECT_HINT if parcel.carrier is Carrier.UKRPOSHTA else ""
        return f"📦 Посилка в {_IN.get(parcel.carrier, parcel.carrier.value)}", f"{title} ({parcel.mail_no}){hint}"
    if moment == "at_pickup_point":
        return "📬 Чекає на отримання", f"{title}\n{parcel.location}" if parcel.location else title
    return "⚠️ Проблема з посилкою", f"{title} ({parcel.mail_no}): {parcel.status_text}"


class ParcelNotifier:
    """One for the whole Home Assistant, shared by all AliExpress accounts."""

    def __init__(self, hass: HomeAssistant) -> None:
        self.hass = hass
        self._store: Store[dict[str, Any]] = Store(hass, 1, f"{DOMAIN}.notify")
        self._topic_created = False

    async def async_parcel_moment(self, parcel: Parcel, moment: Moment) -> None:
        """At most one push per parcel and moment, also across restarts (parcel.notified is stored)."""
        if moment in parcel.notified:
            return
        parcel.notified.add(moment)
        await self._send(*message_for(parcel, moment))

    async def async_session_expired(self) -> None:
        await self._send(SESSION_TITLE, SESSION_MESSAGE)

    async def async_ensure_topic(self) -> None:
        """Create the topic once, as soon as ha-notify-subscriptions is there (so the owner can subscribe early)."""
        if self._topic_created or not self.hass.services.has_service(NOTIFY_DOMAIN, "set_topic"):
            return
        data = await self._store.async_load() or {}
        if not data.get("topic_created"):
            try:
                await self.hass.services.async_call(NOTIFY_DOMAIN, "set_topic", dict(TOPIC), blocking=True)
            except HomeAssistantError as err:
                _LOGGER.debug("Parcels topic not created: %s", err)
                return
            await self._store.async_save({"topic_created": True})
        self._topic_created = True

    async def _send(self, title: str, message: str) -> None:
        if not self.hass.services.has_service(NOTIFY_DOMAIN, "send"):
            return
        try:
            await self.async_ensure_topic()
            await self.hass.services.async_call(
                NOTIFY_DOMAIN, "send", {"topic": TOPIC_ID, "title": title, "message": message}, blocking=True
            )
        except HomeAssistantError as err:  # e.g. the owner removed the topic: no push, no failure
            _LOGGER.debug("Parcel push not sent: %s", err)
