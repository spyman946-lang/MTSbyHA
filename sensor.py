"""Sensors for MTS Belarus."""

from __future__ import annotations

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import UnitOfInformation
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.typing import StateType
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import MtsByDataUpdateCoordinator
from .parser import MtsAccountData


def _bytes_to_gb(value: int | None) -> float | None:
    if value is None:
        return None
    return round(value / (1024**3), 3)


SENSOR_TYPES: tuple[SensorEntityDescription, ...] = (
    SensorEntityDescription(
        key="balance",
        translation_key="balance",
        device_class=SensorDeviceClass.MONETARY,
        state_class=SensorStateClass.TOTAL,
        native_unit_of_measurement="BYN",
    ),
    SensorEntityDescription(
        key="bonus",
        translation_key="bonus",
        state_class=SensorStateClass.TOTAL,
    ),
    SensorEntityDescription(
        key="traffic_remaining_gb",
        translation_key="traffic_remaining",
        device_class=SensorDeviceClass.DATA_SIZE,
        native_unit_of_measurement=UnitOfInformation.GIGABYTES,
        state_class=SensorStateClass.MEASUREMENT,
    ),
    SensorEntityDescription(
        key="traffic_night_gb",
        translation_key="traffic_night",
        device_class=SensorDeviceClass.DATA_SIZE,
        native_unit_of_measurement=UnitOfInformation.GIGABYTES,
        state_class=SensorStateClass.MEASUREMENT,
    ),
    SensorEntityDescription(
        key="minutes_remaining",
        translation_key="minutes_remaining",
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement="min",
    ),
    SensorEntityDescription(
        key="sms_remaining",
        translation_key="sms_remaining",
        state_class=SensorStateClass.MEASUREMENT,
    ),
    SensorEntityDescription(
        key="debt",
        translation_key="debt",
        device_class=SensorDeviceClass.MONETARY,
        native_unit_of_measurement="BYN",
    ),
    SensorEntityDescription(
        key="monthly_spend",
        translation_key="monthly_spend",
        device_class=SensorDeviceClass.MONETARY,
        native_unit_of_measurement="BYN",
        state_class=SensorStateClass.TOTAL,
    ),
    SensorEntityDescription(
        key="monthly_fee",
        translation_key="monthly_fee",
        device_class=SensorDeviceClass.MONETARY,
        native_unit_of_measurement="BYN",
    ),
    SensorEntityDescription(
        key="credit_limit",
        translation_key="credit_limit",
        device_class=SensorDeviceClass.MONETARY,
        native_unit_of_measurement="BYN",
    ),
)


class MtsBySensor(CoordinatorEntity[MtsByDataUpdateCoordinator], SensorEntity):
    """Representation of an MTS BY sensor."""

    entity_description: SensorEntityDescription

    def __init__(
        self,
        coordinator: MtsByDataUpdateCoordinator,
        description: SensorEntityDescription,
    ) -> None:
        super().__init__(coordinator)
        self.entity_description = description
        entry = coordinator.config_entry
        self._attr_unique_id = f"{entry.entry_id}_{description.key}"
        self._attr_device_info = DeviceInfo(identifiers={(DOMAIN, entry.entry_id)})
        self._attr_name = None

    @property
    def native_value(self) -> StateType:
        data = self.coordinator.data
        key = self.entity_description.key
        if data is None:
            return None
        mapping: dict[str, StateType] = {
            "balance": data.balance,
            "bonus": data.bonus,
            "traffic_remaining_gb": _bytes_to_gb(data.traffic_remaining_bytes),
            "traffic_night_gb": _bytes_to_gb(data.traffic_night_bytes),
            "minutes_remaining": data.minutes_remaining,
            "sms_remaining": data.sms_remaining,
            "debt": data.debt,
            "monthly_spend": data.monthly_spend,
            "monthly_fee": data.monthly_fee,
            "credit_limit": data.credit_limit,
        }
        return mapping.get(key)

    @property
    def extra_state_attributes(self) -> dict[str, StateType]:
        data = self.coordinator.data
        if data is None:
            return {}
        attrs: dict[str, StateType] = {
            "phone": data.phone,
            "tariff": data.tariff,
            "account_number": data.account_number,
            "lock_status": data.lock_status,
            "minutes_local": data.minutes_local,
            "minutes_mts": data.minutes_mts,
            "mms_remaining": data.mms_remaining,
        }
        if data.pay_till:
            attrs["pay_till"] = data.pay_till.isoformat()
        return {k: v for k, v in attrs.items() if v is not None}


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up sensors from config entry."""
    coordinator: MtsByDataUpdateCoordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(
        MtsBySensor(coordinator, description) for description in SENSOR_TYPES
    )
