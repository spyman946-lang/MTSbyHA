"""Config flow for MTS Belarus."""

from __future__ import annotations

import logging
from typing import Any

import voluptuous as vol

from homeassistant import config_entries
from homeassistant.core import callback
from homeassistant.data_entry_flow import FlowResult
import homeassistant.helpers.config_validation as cv

from .const import (
    ACCOUNT_TYPE_AUTO,
    ACCOUNT_TYPE_CORPORATE,
    ACCOUNT_TYPE_ORDINARY,
    ACCOUNT_TYPE_PDA,
    CONF_ACCOUNT_NAME,
    CONF_ACCOUNT_TYPE,
    CONF_MONITORED_PHONE,
    CONF_PHONE,
    CONF_PASSWORD,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
)
from .device import build_account_title_from_data, build_entry_unique_id

_LOGGER = logging.getLogger(__name__)

ACCOUNT_TYPES = (
    ACCOUNT_TYPE_AUTO,
    ACCOUNT_TYPE_PDA,
    ACCOUNT_TYPE_CORPORATE,
    ACCOUNT_TYPE_ORDINARY,
)


def _user_schema() -> vol.Schema:
    """Build user step schema (vol.In must be a list, not dict, for HA UI)."""
    return vol.Schema(
        {
            vol.Optional(CONF_ACCOUNT_NAME): cv.string,
            vol.Required(CONF_PHONE): cv.string,
            vol.Required(CONF_PASSWORD): cv.string,
            vol.Required(CONF_ACCOUNT_TYPE, default=ACCOUNT_TYPE_AUTO): vol.In(
                ACCOUNT_TYPES
            ),
            vol.Optional(CONF_MONITORED_PHONE): cv.string,
        }
    )


OPTIONS_SCHEMA = vol.Schema(
    {
        vol.Optional(
            "scan_interval",
            default=DEFAULT_SCAN_INTERVAL,
        ): vol.All(vol.Coerce(int), vol.Range(min=300, max=86400)),
    }
)


@config_entries.HANDLERS.register(DOMAIN)
class MtsByConfigFlow(config_entries.ConfigFlow):
    """Handle config flow. Supports multiple accounts via separate config entries."""

    VERSION = 1

    @staticmethod
    @callback
    def async_get_options_flow(
        config_entry: config_entries.ConfigEntry,
    ) -> MtsByOptionsFlow:
        """Return options handler."""
        return MtsByOptionsFlow()

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        """Handle the initial step."""
        errors: dict[str, str] = {}
        error_placeholders: dict[str, str] | None = None

        if user_input is not None:
            from .api import MtsByApi, MtsByApiError, MtsByAuthError, normalize_phone

            phone_raw = user_input[CONF_PHONE].strip()
            password = user_input[CONF_PASSWORD].strip()
            account_name = (user_input.get(CONF_ACCOUNT_NAME) or "").strip()
            monitored_raw = (user_input.get(CONF_MONITORED_PHONE) or "").strip()
            selected_type = user_input[CONF_ACCOUNT_TYPE]

            try:
                phone = normalize_phone(phone_raw)
                monitored_phone = (
                    normalize_phone(monitored_raw) if monitored_raw else ""
                )
            except MtsByApiError as err:
                errors["base"] = "phone_format"
                error_placeholders = {"reason": str(err)}
            else:
                resolved_type, last_auth_error = await self._validate_credentials(
                    phone,
                    password,
                    selected_type,
                    monitored_raw or None,
                )

                if resolved_type:
                    unique_id = build_entry_unique_id(
                        resolved_type,
                        phone,
                        monitored_phone or None,
                        account_name or None,
                    )
                    await self.async_set_unique_id(unique_id)
                    self._abort_if_unique_id_configured()

                    data = {
                        CONF_PHONE: phone,
                        CONF_PASSWORD: password,
                        CONF_ACCOUNT_TYPE: resolved_type,
                        CONF_MONITORED_PHONE: monitored_phone,
                        CONF_ACCOUNT_NAME: account_name,
                    }
                    return self.async_create_entry(
                        title=build_account_title_from_data(data),
                        data=data,
                    )

                if last_auth_error:
                    errors["base"] = "invalid_auth"
                    error_placeholders = {"reason": last_auth_error}
                else:
                    errors["base"] = "cannot_connect"
                    error_placeholders = {
                        "reason": "ни один режим входа не сработал",
                    }

        kwargs: dict[str, Any] = {
            "step_id": "user",
            "data_schema": _user_schema(),
            "errors": errors,
        }
        if error_placeholders:
            kwargs["error_placeholders"] = error_placeholders

        return self.async_show_form(**kwargs)

    async def _validate_credentials(
        self,
        phone: str,
        password: str,
        account_type: str,
        monitored_phone: str | None,
    ) -> tuple[str | None, str | None]:
        """Try login; return (resolved_account_type, auth_error_message)."""
        from .api import MtsByApi, MtsByApiError, MtsByAuthError

        if account_type == ACCOUNT_TYPE_AUTO:
            types_to_try = [ACCOUNT_TYPE_PDA, ACCOUNT_TYPE_CORPORATE]
        elif account_type == ACCOUNT_TYPE_ORDINARY:
            types_to_try = [ACCOUNT_TYPE_ORDINARY]
        else:
            types_to_try = [account_type]

        last_auth: str | None = None
        last_other: str | None = None

        for try_type in types_to_try:
            api = MtsByApi(
                phone=phone,
                password=password,
                account_type=try_type,
                monitored_phone=monitored_phone,
            )
            try:
                await api.async_validate()
            except MtsByAuthError as err:
                last_auth = str(err)
                _LOGGER.debug("MTS auth failed for %s: %s", try_type, err)
            except MtsByApiError as err:
                last_other = str(err)
                _LOGGER.warning("MTS BY validation failed (%s): %s", try_type, err)
                if "капч" in str(err).lower():
                    return None, str(err)
            except Exception:  # noqa: BLE001
                _LOGGER.exception("Unexpected error during MTS BY setup (%s)", try_type)
                return None, (
                    "Внутренняя ошибка при проверке входа. "
                    "См. журнал Home Assistant."
                )
            else:
                return try_type, None
            finally:
                await api.close()

        if last_other and not last_auth:
            return None, last_other
        return None, last_auth


class MtsByOptionsFlow(config_entries.OptionsFlow):
    """Handle options."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        """Manage the options."""
        if user_input is not None:
            return self.async_create_entry(title="", data=user_input)

        schema = OPTIONS_SCHEMA
        suggested = {
            "scan_interval": self.config_entry.options.get(
                "scan_interval", DEFAULT_SCAN_INTERVAL
            ),
        }
        if hasattr(self, "add_suggested_values_to_schema"):
            schema = self.add_suggested_values_to_schema(OPTIONS_SCHEMA, suggested)

        return self.async_show_form(step_id="init", data_schema=schema)
