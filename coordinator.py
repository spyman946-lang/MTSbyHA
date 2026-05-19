"""Data update coordinator for MTS Belarus."""

from __future__ import annotations

from datetime import timedelta
import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import MtsByApi, MtsByApiError, MtsByAuthError
from .const import (
    CONF_ACCOUNT_TYPE,
    CONF_MONITORED_PHONE,
    CONF_PASSWORD,
    CONF_PHONE,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
)
from .parser import MtsAccountData

_LOGGER = logging.getLogger(__name__)


class MtsByDataUpdateCoordinator(DataUpdateCoordinator[MtsAccountData]):
    """Fetch MTS account data."""

    config_entry: ConfigEntry

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self.config_entry = entry
        self.api = MtsByApi(
            phone=entry.data[CONF_PHONE],
            password=entry.data[CONF_PASSWORD],
            account_type=entry.data[CONF_ACCOUNT_TYPE],
            monitored_phone=entry.data.get(CONF_MONITORED_PHONE) or None,
        )
        super().__init__(
            hass,
            _LOGGER,
            name=DOMAIN,
            update_interval=timedelta(
                seconds=entry.options.get("scan_interval", DEFAULT_SCAN_INTERVAL)
            ),
        )

    async def _async_update_data(self) -> MtsAccountData:
        try:
            return await self.api.async_fetch_account()
        except MtsByAuthError as err:
            raise UpdateFailed(f"Ошибка авторизации: {err}") from err
        except MtsByApiError as err:
            raise UpdateFailed(str(err)) from err
