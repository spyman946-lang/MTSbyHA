"""Device registry helpers."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.helpers import device_registry as dr

from .const import (
    ACCOUNT_TYPE_CORPORATE,
    ACCOUNT_TYPE_ORDINARY,
    ACCOUNT_TYPE_PDA,
    CONF_ACCOUNT_NAME,
    CONF_ACCOUNT_TYPE,
    CONF_MONITORED_PHONE,
    CONF_PHONE,
    DOMAIN,
)

_ACCOUNT_TYPE_LABELS = {
    ACCOUNT_TYPE_PDA: "Мой МТС / PDA",
    ACCOUNT_TYPE_CORPORATE: "Корпоративный",
    ACCOUNT_TYPE_ORDINARY: "Интернет-помощник",
}


def build_account_title_from_data(data: dict[str, str]) -> str:
    """Human-readable title from config entry data."""
    custom = (data.get(CONF_ACCOUNT_NAME) or "").strip()
    if custom:
        return f"МТС {custom}"
    phone = data[CONF_PHONE]
    monitored = (data.get(CONF_MONITORED_PHONE) or "").strip()
    if monitored and monitored != phone:
        return f"МТС +375{phone} → +375{monitored}"
    return f"МТС +375{phone}"


def build_account_title(entry: ConfigEntry) -> str:
    """Human-readable title for a config entry."""
    return build_account_title_from_data(entry.data)


def build_entry_unique_id(
    account_type: str,
    phone: str,
    monitored_phone: str | None = None,
    account_name: str | None = None,
) -> str:
    """Stable unique id for config entry (allows multiple accounts in HA)."""
    monitored = (monitored_phone or "").strip()
    name = (account_name or "").strip()
    parts = [account_type, phone]
    if monitored and monitored != phone:
        parts.append(monitored)
    if name:
        parts.append(name.lower().replace(" ", "_"))
    return "_".join(parts)


def register_device(
    entry: ConfigEntry,
    device_registry: dr.DeviceRegistry,
) -> None:
    """Register one device per config entry."""
    phone = entry.data[CONF_PHONE]
    monitored = (entry.data.get(CONF_MONITORED_PHONE) or "").strip()
    account_type = entry.data[CONF_ACCOUNT_TYPE]

    device_registry.async_get_or_create(
        config_entry_id=entry.entry_id,
        identifiers={(DOMAIN, entry.entry_id)},
        name=build_account_title(entry),
        manufacturer="МТС",
        model=_ACCOUNT_TYPE_LABELS.get(account_type, account_type),
        sw_version=None,
        configuration_url="https://ihelper.mts.by/",
    )
