"""Месяцы, даты выплат и их человеческое оформление."""

from __future__ import annotations

from datetime import date, timedelta

from .formatting import NNBSP

PAYOUT_DAY = 5  # кэшбэк за месяц выплачивается 5-го числа следующего месяца

_NOMINATIVE = ("январь", "февраль", "март", "апрель", "май", "июнь", "июль", "август", "сентябрь", "октябрь", "ноябрь", "декабрь")
_GENITIVE = ("января", "февраля", "марта", "апреля", "мая", "июня", "июля", "августа", "сентября", "октября", "ноября", "декабря")


def month_shift(month: str, delta: int) -> str:
    """«2026-12» на -1 → «2026-11»."""
    idx = int(month[:4]) * 12 + int(month[5:7]) - 1 + delta
    return f"{idx // 12:04d}-{idx % 12 + 1:02d}"


def month_days(month: str) -> int:
    first = date(int(month[:4]), int(month[5:7]), 1)
    return (date(first.year + (first.month == 12), 1 if first.month == 12 else first.month + 1, 1) - first).days


def payout_date(month: str) -> date:
    """Кэшбэк за месяц выплачивается 5-го числа следующего месяца; выходной — перенос на понедельник."""
    y, m = int(month[:4]), int(month[5:7])
    day = date(y + (m == 12), 1 if m == 12 else m + 1, PAYOUT_DAY)
    while day.weekday() >= 5:
        day += timedelta(days=1)
    return day


def fmt_date(day: date) -> str:
    return f"{day.day} {_GENITIVE[day.month - 1]} {day.year}"


def fmt_month(month: str) -> str:
    return f"{_NOMINATIVE[int(month[5:7]) - 1]} {month[:4]}"


def fmt_period(months: list[str]) -> str:
    """Непрерывный список месяцев одним текстом: «сентябрь – ноябрь 2026» или «ноябрь 2026 – январь 2027».

    Интервал — среднее тире с узкими неразрывными пробелами по бокам (редполитика дизайн-системы).
    """
    first, last = months[0], months[-1]
    if len(months) == 1:
        return fmt_month(first)
    if first[:4] == last[:4]:
        return f"{_NOMINATIVE[int(first[5:7]) - 1]}{NNBSP}–{NNBSP}{fmt_month(last)}"
    return f"{fmt_month(first)}{NNBSP}–{NNBSP}{fmt_month(last)}"
