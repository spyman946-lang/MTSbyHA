"""HTML parsers for MTS Belarus self-care pages."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime
from html import unescape
from typing import Any


@dataclass
class MtsAccountData:
    """Parsed account information."""

    phone: str | None = None
    tariff: str | None = None
    balance: float | None = None
    bonus: float | None = None
    minutes_remaining: float | None = None
    minutes_local: float | None = None
    minutes_mts: float | None = None
    sms_remaining: float | None = None
    mms_remaining: float | None = None
    traffic_remaining_bytes: int | None = None
    traffic_night_bytes: int | None = None
    debt: float | None = None
    pay_till: datetime | None = None
    monthly_spend: float | None = None
    monthly_fee: float | None = None
    credit_limit: float | None = None
    account_number: str | None = None
    lock_status: str | None = None
    raw: dict[str, Any] = field(default_factory=dict)


_TAG_RE = re.compile(r"<[^>]+>")
_WS_RE = re.compile(r"\s{2,}")


def _clean_text(value: str | None) -> str:
    if not value:
        return ""
    text = unescape(value)
    text = _TAG_RE.sub(" ", text)
    text = text.replace("\xa0", " ").replace("−", "-")
    return _WS_RE.sub(" ", text).strip()


def _parse_number_text(raw: str) -> float | None:
    cleaned = _clean_text(raw).replace(" ", "").replace(",", ".")
    if not cleaned:
        return None
    try:
        return float(cleaned)
    except ValueError:
        return None


def _float_from_match(match: re.Match[str]) -> float | None:
    """Extract float from the first non-empty capturing group."""
    for group in match.groups():
        if group is None:
            continue
        value = _parse_number_text(group)
        if value is not None:
            return value
    return None


def _first_float(patterns: list[str], html: str) -> float | None:
    for pattern in patterns:
        match = re.search(pattern, html, re.IGNORECASE | re.DOTALL)
        if not match:
            continue
        value = _float_from_match(match)
        if value is not None:
            return value
    return None


def _sum_float(pattern: str, html: str) -> float | None:
    total = 0.0
    found = False
    for match in re.finditer(pattern, html, re.IGNORECASE | re.DOTALL):
        value = _float_from_match(match)
        if value is not None:
            total += value
            found = True
    return total if found else None


def _sum_float_patterns(patterns: list[str], html: str) -> float | None:
    """Sum floats matched by several independent patterns."""
    total = 0.0
    found = False
    for pattern in patterns:
        chunk = _sum_float(pattern, html)
        if chunk is not None:
            total += chunk
            found = True
    return total if found else None


def _parse_traffic(value: str | None) -> int | None:
    text = _clean_text(value).lower().replace(",", ".")
    if not text:
        return None
    match = re.search(r"([\d.]+)\s*([kmgкмг]?[бb]|байт|byte)", text)
    if not match:
        return None
    amount = float(match.group(1))
    unit = match.group(2).lower()
    if unit.startswith("g") or unit.startswith("г"):
        return int(amount * 1024**3)
    if unit.startswith("m") or unit.startswith("м"):
        return int(amount * 1024**2)
    if unit.startswith("k") or unit.startswith("к"):
        return int(amount * 1024)
    return int(amount)


def _sum_traffic(patterns: list[str], html: str) -> int | None:
    total = 0
    found = False
    for pattern in patterns:
        for match in re.finditer(pattern, html, re.IGNORECASE | re.DOTALL):
            chunk = _parse_traffic(match.group(0))
            if chunk is not None:
                total += chunk
                found = True
    return total if found else None


def parse_account_status(html: str, data: MtsAccountData | None = None) -> MtsAccountData:
    """Parse account status page (PDA or web)."""
    result = data or MtsAccountData()

    result.minutes_local = _sum_float_patterns(
        [
            r"[\d.,]+\s*льготных минут:\s*([\d.,\s]+)\s*мин",
            r"внутр?и страны:\s*([\d.,]+)\s*мин",
            r"Использовано:\s*([\d.,]+).*?мин[^\s]* местных",
        ],
        html,
    )
    result.minutes_mts = _sum_float(r"МТС:\s*([\d.,]+)\s*мин", html)
    result.minutes_remaining = _sum_float_patterns(
        [
            r"Остаток пакета минут:.*?([\d.,]+)\.",
            r"Остаток бонуса:.*?([\d.,]+?)\s*мин",
            r"Осталось\s*([\d.,]+)\s*мин",
            r"Остаток:\s*([\d.,]+)\s*мин",
            r"Остаток мин.*?([\d.,]+)\s*мин",
            r":\s*([\d.,]+)\s*мин\.?\s+до",
        ],
        html,
    )
    result.sms_remaining = _first_float(
        [
            r"(?:Осталось|Остаток)[^\d]*(\d+).*?(?:sms|смс)",
            r"SMS:\s*([\d.,]+)\s*шт",
        ],
        html,
    )
    result.mms_remaining = _first_float(
        [r"(?:Осталось|Остаток)[^\d]*(\d+).*?(?:mms|ммс)"],
        html,
    )
    result.debt = _first_float(
        [
            r"Сумма по неоплаченным счетам.*?([-\d.,]+)",
            r"оплатить до(?:[\s\S](?!<\/td>))*?<strong[^>]*>([^<]*)",
        ],
        html,
    )
    result.traffic_night_bytes = _sum_traffic(
        [r"Интернет\s*ночной:[\s\S]*?(?:[Мkmgкмг][Ббb]|байт|byte)"],
        html,
    )
    result.traffic_remaining_bytes = _sum_traffic(
        [
            r"(?:Осталось|Остаток)[^<]*?\d+[.,]?\d*\s*[kmgкмг][бb]",
            r":[^<]*?\d+[.,]?\d*\s*[kmgкмг][бb]",
        ],
        html,
    )
    result.monthly_spend = _first_float(
        [r"Израсходовано по номеру[^<]*?(?:<strong>|:)([\s\S]*?)(?:</strong>|</p>|</td>)"],
        html,
    )
    result.credit_limit = _first_float(
        [r"(?:Сумма кредитного лимита|Кредитный лимит)[\s\S]*?(-?\d+[\d.,]*)"],
        html,
    )

    account_match = re.search(r"№\s*([^<:]{3,})", html)
    if account_match:
        result.account_number = _clean_text(account_match.group(1))

    lock_match = re.search(
        r'class="account-status-lock".*>(Номер[^<]*)', html, re.IGNORECASE
    )
    if lock_match:
        result.lock_status = _clean_text(lock_match.group(1))

    pay_match = re.search(r"оплатить до.*?([\d.,/]+)", html, re.IGNORECASE)
    if pay_match:
        raw = pay_match.group(1)
        for fmt in ("%d.%m.%Y", "%d/%m/%Y", "%d.%m.%y"):
            try:
                result.pay_till = datetime.strptime(raw.strip(), fmt)
                break
            except ValueError:
                continue

    return result


def parse_home_pda(html: str, data: MtsAccountData | None = None) -> MtsAccountData:
    """Parse PDA home page after login."""
    result = data or MtsAccountData()
    tariff_match = re.search(r"Тарифный план.*?>(.*?)</", html, re.IGNORECASE | re.DOTALL)
    if tariff_match:
        result.tariff = _clean_text(tariff_match.group(1))
    result.balance = _first_float([r"Баланс.*?>([-\d.,\s]+)"], html)
    phone_match = re.search(r"Ваш телефон:.*?>([^<]*)", html, re.IGNORECASE)
    if phone_match:
        result.phone = _clean_text(phone_match.group(1))
    return result


def parse_home_ordinary(html: str, data: MtsAccountData | None = None) -> MtsAccountData:
    """Parse ordinary SelfCare home page."""
    result = data or MtsAccountData()
    tariff_match = re.search(r"Тарифный план.*?>([^<]*)", html, re.IGNORECASE)
    if tariff_match:
        result.tariff = _clean_text(tariff_match.group(1))
    balance_match = re.search(
        r'id="customer-info-balance[^>]*>([\s\S]*?)</span>',
        html,
        re.IGNORECASE,
    )
    if balance_match:
        result.balance = _first_float([r"([-\d.,]+)"], balance_match.group(1))
    phone_match = re.search(r"Номер:.*?>([^<]*)", html, re.IGNORECASE)
    if phone_match:
        result.phone = _clean_text(phone_match.group(1))
    return result
