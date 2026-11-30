"""Parcel counts per AliExpress account, plus the last successful AliExpress sync."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorEntityDescription
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from . import AliExpressOrdersConfigEntry
from .const import DOMAIN
from .coordinator import ParcelsCoordinator
from .merge import parcel_title
from .models import ParcelStatus

_MOVING = (ParcelStatus.IN_TRANSIT, ParcelStatus.PROBLEM, ParcelStatus.RETURNING, ParcelStatus.UNKNOWN)


def _count(coordinator: ParcelsCoordinator, statuses: tuple[ParcelStatus, ...]) -> int:
    return sum(1 for parcel in coordinator.state.parcels.values() if parcel.status in statuses)


def _waiting(coordinator: ParcelsCoordinator) -> dict[str, Any]:
    return {
        "parcels": [
            {
                "title": parcel_title(parcel),
                "carrier": parcel.carrier.value,
                "location": parcel.location,
                "since": parcel.history[-1].time.isoformat() if parcel.history else None,
            }
            for parcel in coordinator.state.parcels.values()
            if parcel.status is ParcelStatus.AT_PICKUP_POINT
        ]
    }


@dataclass(frozen=True, kw_only=True)
class ParcelSensorDescription(SensorEntityDescription):
    value: Callable[[ParcelsCoordinator], Any]
    attributes: Callable[[ParcelsCoordinator], dict[str, Any]] | None = None


SENSORS = (
    ParcelSensorDescription(key="in_transit", translation_key="in_transit", value=lambda c: _count(c, _MOVING)),
    ParcelSensorDescription(
        key="awaiting_pickup",
        translation_key="awaiting_pickup",
        value=lambda c: _count(c, (ParcelStatus.AT_PICKUP_POINT,)),
        attributes=_waiting,
    ),
    ParcelSensorDescription(
        key="awaiting_shipment",
        translation_key="awaiting_shipment",
        value=lambda c: _count(c, (ParcelStatus.AWAITING_SHIPMENT,)),
    ),
    ParcelSensorDescription(
        key="last_sync",
        translation_key="last_sync",
        device_class=SensorDeviceClass.TIMESTAMP,
        entity_category=EntityCategory.DIAGNOSTIC,
        value=lambda c: c.state.last_ali_sync,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant, entry: AliExpressOrdersConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    async_add_entities(ParcelSensor(entry.runtime_data, description) for description in SENSORS)


class ParcelSensor(CoordinatorEntity[ParcelsCoordinator], SensorEntity):
    _attr_has_entity_name = True
    entity_description: ParcelSensorDescription

    def __init__(self, coordinator: ParcelsCoordinator, description: ParcelSensorDescription) -> None:
        super().__init__(coordinator)
        assert coordinator.config_entry is not None
        entry_id = coordinator.config_entry.entry_id
        self.entity_description = description
        self._attr_unique_id = f"{entry_id}_{description.key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry_id)},
            name="AliExpress Orders",
            manufacturer="AliExpress",
            entry_type=DeviceEntryType.SERVICE,
        )

    @property
    def native_value(self) -> Any:
        return self.entity_description.value(self.coordinator)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        if self.entity_description.attributes is None:
            return None
        return self.entity_description.attributes(self.coordinator)
