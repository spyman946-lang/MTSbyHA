"""MTS Belarus self-care API client."""

from __future__ import annotations

import logging
import re
from typing import Any
from urllib.parse import quote

import aiohttp

from .const import (
    ACCOUNT_TYPE_CORPORATE,
    ACCOUNT_TYPE_ORDINARY,
    ACCOUNT_TYPE_PDA,
    BASE_URL_CORPORATE,
    BASE_URL_ORDINARY,
    BASE_URL_PDA,
    USER_AGENT,
)
from .parser import MtsAccountData, parse_account_status, parse_home_ordinary, parse_home_pda

_LOGGER = logging.getLogger(__name__)

PDA_RETURN_LINK = "https://ihelper.mts.by/SelfCarePda/Home.mvc"
PDA_LOGON_URL = (
    "https://ihelper.mts.by/SelfCarePda/Security.mvc/LogOn"
    f"?returnLink={quote(PDA_RETURN_LINK, safe='')}"
)


class MtsByAuthError(Exception):
    """Authentication failed."""


class MtsByApiError(Exception):
    """API request failed."""


def normalize_phone(phone: str) -> str:
    """Normalize Belarus mobile number to 9 digits (without country code)."""
    digits = re.sub(r"\D", "", phone.strip())
    if digits.startswith("375") and len(digits) >= 12:
        digits = digits[3:]
    if len(digits) == 10 and digits.startswith("0"):
        digits = digits[1:]
    if len(digits) != 9:
        raise MtsByApiError(
            "Номер должен содержать 9 цифр (например 291234567). "
            "Можно вводить с +375 или с 0 в начале."
        )
    return digits


class MtsByApi:
    """Client for ihelper.mts.by (PDA / corporate / ordinary)."""

    def __init__(
        self,
        phone: str,
        password: str,
        account_type: str = ACCOUNT_TYPE_PDA,
        monitored_phone: str | None = None,
        session: aiohttp.ClientSession | None = None,
    ) -> None:
        self._phone = normalize_phone(phone)
        self._password = password.strip()
        self._account_type = account_type
        self._monitored_phone = (
            normalize_phone(monitored_phone) if monitored_phone else None
        )
        self._session = session
        self._owns_session = session is None
        self._base_url = self._resolve_base_url(account_type)

    @staticmethod
    def _resolve_base_url(account_type: str) -> str:
        if account_type == ACCOUNT_TYPE_CORPORATE:
            return BASE_URL_CORPORATE
        if account_type == ACCOUNT_TYPE_ORDINARY:
            return BASE_URL_ORDINARY
        return BASE_URL_PDA

    def _headers(self, *, referer: str | None = None) -> dict[str, str]:
        headers = {
            "User-Agent": USER_AGENT,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "ru-RU,ru;q=0.9,en;q=0.8",
        }
        if referer:
            headers["Referer"] = referer
            headers["Origin"] = "https://ihelper.mts.by"
        return headers

    async def _get_session(self) -> aiohttp.ClientSession:
        if self._session is None:
            timeout = aiohttp.ClientTimeout(total=60)
            jar = aiohttp.CookieJar(unsafe=True)
            self._session = aiohttp.ClientSession(
                timeout=timeout,
                cookie_jar=jar,
                headers=self._headers(),
            )
        return self._session

    async def close(self) -> None:
        if self._owns_session and self._session is not None:
            await self._session.close()
            self._session = None

    async def async_validate(self) -> None:
        """Validate credentials (login only, minimal requests)."""
        session = await self._get_session()
        if self._account_type == ACCOUNT_TYPE_ORDINARY:
            raise MtsByApiError(
                "Полный интернет-помощник требует ввод капчи. "
                "Выберите «Мой МТС / PDA» или «Корпоративный»."
            )
        if self._account_type == ACCOUNT_TYPE_PDA:
            await self._login_pda(session)
            status_html = await self._request_text(
                session, "GET", f"{self._base_url}Account.mvc/Status"
            )
            if not _is_pda_logged_in(status_html):
                raise MtsByAuthError(
                    "Сессия не создана. Проверьте пароль (*111*17#) и тип кабинета."
                )
            return

        await self._login_web(session)
        status_html = await self._request_text(
            session, "GET", f"{self._base_url}account-status.aspx"
        )
        if not _is_web_logged_in(status_html):
            raise MtsByAuthError(
                "Сессия не создана. Для корпоративного кабинета проверьте номер и пароль."
            )

    async def async_fetch_account(self) -> MtsAccountData:
        """Login and fetch account data."""
        session = await self._get_session()
        if self._account_type == ACCOUNT_TYPE_PDA:
            return await self._fetch_pda(session)
        if self._account_type == ACCOUNT_TYPE_ORDINARY:
            raise MtsByApiError(
                "Полный интернет-помощник требует капчу. Используйте режим PDA или корпоративный."
            )
        return await self._fetch_web(session)

    async def _login_pda(self, session: aiohttp.ClientSession) -> str:
        """Log in to PDA self-care; returns authenticated home HTML."""
        login_html = await self._request_text(
            session,
            "GET",
            f"{self._base_url}",
            headers=self._headers(),
        )
        token = _extract_request_verification_token(login_html)
        if not token:
            raise MtsByApiError("Не найден токен безопасности на странице входа МТС")

        payload = {
            "username": self._phone,
            "password": self._password,
            "__RequestVerificationToken": token,
        }
        post_html = await self._request_text(
            session,
            "POST",
            PDA_LOGON_URL,
            data=payload,
            headers=self._headers(referer=f"{self._base_url}Security.mvc/LogOn"),
            allow_redirects=True,
        )
        _raise_pda_login_errors(post_html)

        if _is_pda_logged_in(post_html):
            return post_html

        home_html = await self._request_text(
            session,
            "GET",
            f"{self._base_url}Home.mvc",
            headers=self._headers(referer=PDA_LOGON_URL),
        )
        _raise_pda_login_errors(home_html)
        if not _is_pda_logged_in(home_html):
            raise MtsByAuthError(
                "Не удалось войти в PDA-кабинет. "
                "Проверьте пароль интернет-помощника и что номер не заблокирован."
            )
        return home_html

    async def _fetch_pda(self, session: aiohttp.ClientSession) -> MtsAccountData:
        home_html = await self._login_pda(session)

        if self._monitored_phone and self._monitored_phone != self._phone:
            await self._request_text(session, "GET", f"{self._base_url}MyPhoneNumbers.mvc")
            home_html = await self._request_text(
                session,
                "GET",
                f"{self._base_url}MyPhoneNumbers.mvc/Change"
                f"?phoneNumber=375{self._monitored_phone}",
            )
            _raise_pda_login_errors(home_html)
            if not _is_pda_logged_in(home_html):
                raise MtsByApiError(
                    f"Нет доступа к номеру 375{self._monitored_phone} "
                    "или номер указан неверно"
                )

        data = parse_home_pda(home_html)
        status_html = await self._request_text(
            session, "GET", f"{self._base_url}Account.mvc/Status"
        )
        if not _is_pda_logged_in(status_html):
            raise MtsByAuthError("Сессия истекла при загрузке данных счёта")
        data = parse_account_status(status_html, data)

        try:
            tariff_html = await self._request_text(
                session, "GET", f"{self._base_url}TariffChange.mvc"
            )
            fee = re.search(
                r"(?:Ежемесячная плата|Абонентская плата:)[^\d]*([\d.,]+)",
                tariff_html,
                re.IGNORECASE,
            )
            if fee:
                data.monthly_fee = float(fee.group(1).replace(",", "."))
        except (MtsByApiError, ValueError) as err:
            _LOGGER.debug("TariffChange skipped: %s", err)

        return data

    async def _login_web(self, session: aiohttp.ClientSession) -> str:
        """Log in to corporate/ordinary web self-care."""
        logon_url = f"{self._base_url}logon.aspx"
        login_html = await self._request_text(session, "GET", logon_url)

        if "GenerateCaptcha" in login_html or "captchaBox" in login_html:
            raise MtsByApiError(
                "На странице входа требуется капча. "
                "Используйте режим «Мой МТС / PDA» или «Корпоративный»."
            )

        viewstate = _extract_hidden(login_html, "__VIEWSTATE")
        generator = _extract_hidden(login_html, "__VIEWSTATEGENERATOR")

        if self._account_type == ACCOUNT_TYPE_CORPORATE:
            payload: dict[str, Any] = {
                "__VIEWSTATE": viewstate or "",
                "__VIEWSTATEGENERATOR": generator or "",
                "ctl00$MainContent$tbPhoneNumber": self._phone,
                "ctl00$MainContent$tbPassword": self._password,
                "ctl00$MainContent$btnEnter": "Войти",
            }
        else:
            payload = {
                "phoneNumber": f"375{self._phone}",
                "password": self._password,
                "submit": "Go",
            }

        home_html = await self._request_text(
            session,
            "POST",
            logon_url,
            data=payload,
            headers=self._headers(referer=logon_url),
            allow_redirects=True,
        )
        _raise_web_login_errors(home_html)
        if not _is_web_logged_in(home_html):
            default_html = await self._request_text(
                session, "GET", f"{self._base_url}default.aspx"
            )
            if _is_web_logged_in(default_html):
                return default_html
            raise MtsByAuthError(
                "Не удалось войти в веб-кабинет. Проверьте номер, пароль и тип кабинета."
            )
        return home_html

    async def _fetch_web(self, session: aiohttp.ClientSession) -> MtsAccountData:
        home_html = await self._login_web(session)

        if self._monitored_phone and self._monitored_phone != self._phone:
            home_html = await self._switch_web_phone(session, self._monitored_phone)

        data = parse_home_ordinary(home_html)
        if "account-status.aspx" not in home_html.lower():
            status_html = await self._request_text(
                session, "GET", f"{self._base_url}account-status.aspx"
            )
        else:
            status_html = home_html
        if not _is_web_logged_in(status_html):
            raise MtsByAuthError("Сессия истекла при загрузке данных счёта")
        data = parse_account_status(status_html, data)

        try:
            bonus_html = await self._request_text(
                session, "GET", f"{self._base_url}bonus.aspx"
            )
            bonus_match = re.search(
                r"Ваш бонусный счёт:\s*([^<]+)", bonus_html, re.IGNORECASE
            )
            if bonus_match:
                raw = bonus_match.group(1).replace(",", ".").strip()
                data.bonus = float(re.sub(r"[^\d.\-]", "", raw))
        except (MtsByApiError, ValueError) as err:
            _LOGGER.debug("Bonus page skipped: %s", err)

        return data

    async def _switch_web_phone(
        self, session: aiohttp.ClientSession, phone: str
    ) -> str:
        html = await self._request_text(
            session, "GET", f"{self._base_url}my-phone-numbers.aspx"
        )
        viewstate = _extract_hidden(html, "__VIEWSTATE")
        payload = {
            "ctl00_sm_HiddenField": "",
            "__EVENTTARGET": "ctl00$MainContent$transitionLink",
            "__EVENTARGUMENT": f"375{phone}",
            "__VIEWSTATE": viewstate or "",
        }
        switched = await self._request_text(
            session,
            "POST",
            f"{self._base_url}my-phone-numbers.aspx",
            data=payload,
            headers=self._headers(referer=f"{self._base_url}my-phone-numbers.aspx"),
        )
        if "Мои номера" in switched:
            raise MtsByApiError(
                f"Нет доступа к номеру 375{phone} или номер указан неверно"
            )
        return switched

    async def _request_text(
        self,
        session: aiohttp.ClientSession,
        method: str,
        url: str,
        data: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
        allow_redirects: bool = True,
    ) -> str:
        try:
            async with session.request(
                method,
                url,
                data=data,
                headers=headers,
                allow_redirects=allow_redirects,
            ) as response:
                body = await response.read()
                if response.status >= 400:
                    raise MtsByApiError(
                        f"HTTP {response.status} при запросе {url}"
                    )
                charset = response.charset
                if not charset:
                    ctype = response.headers.get("Content-Type", "")
                    match = re.search(r"charset=([\w-]+)", ctype, re.I)
                    charset = match.group(1) if match else "utf-8"
                try:
                    return body.decode(charset, errors="replace")
                except LookupError:
                    return body.decode("utf-8", errors="replace")
        except aiohttp.ClientError as err:
            raise MtsByApiError(f"Ошибка сети: {err}") from err


def _extract_request_verification_token(html: str) -> str | None:
    match = re.search(
        r'name="__RequestVerificationToken"[^>]*value="([^"]+)"',
        html,
        re.IGNORECASE,
    )
    if match:
        return match.group(1)
    match = re.search(
        r'value="([^"]+)"[^>]*name="__RequestVerificationToken"',
        html,
        re.IGNORECASE,
    )
    return match.group(1) if match else None


def _extract_hidden(html: str, name: str) -> str | None:
    match = re.search(
        rf'name="{re.escape(name)}"[^>]*value="([^"]*)"',
        html,
        re.IGNORECASE,
    )
    if match:
        return match.group(1)
    match = re.search(
        rf'value="([^"]*)"[^>]*name="{re.escape(name)}"',
        html,
        re.IGNORECASE,
    )
    return match.group(1) if match else None


def _is_pda_login_page(html: str) -> bool:
    return 'name="username"' in html and "Security.mvc/LogOn" in html


def _is_pda_logged_in(html: str) -> bool:
    if _is_pda_login_page(html):
        return False
    return "Security.mvc/LogOff" in html or "Баланс" in html


def _is_web_logged_in(html: str) -> bool:
    return "logoff.aspx" in html.lower()


def _raise_pda_login_errors(html: str) -> None:
    error_list = re.search(
        r'<ul class="operation-results-error">([\s\S]*?)</ul>',
        html,
        re.IGNORECASE,
    )
    if error_list:
        text = re.sub(r"<[^>]+>", " ", error_list.group(1)).strip()
        if text:
            raise MtsByAuthError(text)

    if _is_pda_login_page(html):
        err = re.search(
            r"<h1>\s*Ошибка\s*</h1>\s*<p>(.*?)</p>",
            html,
            re.IGNORECASE | re.DOTALL,
        )
        if err:
            raise MtsByAuthError(re.sub(r"<[^>]+>", "", err.group(1)).strip())


def _raise_web_login_errors(html: str) -> None:
    if _is_web_logged_in(html):
        return
    block = re.search(
        r'class="logon-result-block"[^>]*>([\s\S]*?)</div>',
        html,
        re.IGNORECASE,
    )
    if block:
        text = re.sub(r"<[^>]+>", " ", block.group(1)).strip()
        if text:
            raise MtsByAuthError(text)
    err = re.search(
        r'<div class="error[^"]*">([\s\S]*?)</div>',
        html,
        re.IGNORECASE,
    )
    if err:
        message = re.sub(r"<[^>]+>", " ", err.group(1)).strip()
        if message:
            raise MtsByAuthError(message)
    err = re.search(
        r"<h1>\s*Ошибка\s*</h1>\s*<p>(.*?)</p>",
        html,
        re.IGNORECASE | re.DOTALL,
    )
    if err:
        raise MtsByAuthError(re.sub(r"<[^>]+>", "", err.group(1)).strip())
