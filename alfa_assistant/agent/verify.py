"""Проверка чисел в ответе: каждое число и каждая дата должны быть в результатах инструментов.

Так ассистент не сможет наврать в деньгах: если модель придумала или пересчитала число,
пользователю показывают ответ по шаблону из тех же результатов.
"""

from __future__ import annotations

import re
from collections.abc import Iterable

# Число: 1244, 1 284, 89,90, 0,5 — разделитель групп это обычный или неразрывный пробел.
_NUMBER = re.compile(r"\d+(?:[ \u00a0\u202f]\d{3})*(?:[.,]\d+)?")
# Нумерованный список в начале строки («1. Молоко…») — это не число из расчётов.
_LIST_MARKER = re.compile(r"(?m)^\s*\d+[.)]\s+")
# Даты в трёх видах: 05.01.2027 у модели, 2027-01-05 в данных инструмента, «5 января 2027» в готовых строках.
_DOTTED_DATE = re.compile(r"\b(\d{1,2})\.(\d{1,2})\.(\d{2,4})\b")
_ISO_DATE = re.compile(r"\b(\d{4})-(\d{1,2})-(\d{1,2})(?!\d)")
_MONTHS = ("январ", "феврал", "март", "апрел", "ма", "июн", "июл", "август", "сентябр", "октябр", "ноябр", "декабр")
_RU_DATE = re.compile(r"\b(\d{1,2})\s+(" + "|".join(_MONTHS) + r")[а-я]*\s+(\d{4})\b", re.IGNORECASE)  # «март» раньше «ма»: марта ≠ мая
_MONTH_INDEX = {name: number for number, name in enumerate(_MONTHS, start=1)}


def normalize_number(text: str) -> str:
    """«1 284,50» → «1284.5», «05» → «5», «00» → «0»."""
    value = text.replace("\u00a0", "").replace("\u202f", "").replace(" ", "").replace(",", ".")
    if "." in value:
        value = value.rstrip("0").rstrip(".")
    else:
        value = value.lstrip("0") or "0"
    return value


def _date_token(day: str, month: str, year: str) -> str:
    return f"date:{int('20' + year if len(year) == 2 else year):04d}-{int(month):02d}-{int(day):02d}"


def numbers_in(text: str) -> list[str]:
    """Все числа текста. Дата — один токен «date:ГГГГ-ММ-ДД»: день, месяц и год сверяются вместе,
    чтобы нельзя было назвать верный день, но чужой месяц или год."""
    dates = [_date_token(day, month, year) for day, month, year in _DOTTED_DATE.findall(text)]
    dates += [_date_token(day, str(_MONTH_INDEX[month.lower()]), year) for day, month, year in _RU_DATE.findall(text)]
    dates += [_date_token(day, month, year) for year, month, day in _ISO_DATE.findall(text)]
    text = _RU_DATE.sub(" ", _DOTTED_DATE.sub(" ", text))
    text = _LIST_MARKER.sub("", text)
    return dates + [normalize_number(match) for match in _NUMBER.findall(text)]


def allowed_numbers(payloads: Iterable[str], extra: Iterable[str] = ()) -> set[str]:
    """Все числа и даты, которые разрешено называть: из результатов инструментов и из допущенных источников."""
    return {number for source in (*payloads, *extra) for number in numbers_in(source)}


def verify(answer: str, allowed: set[str]) -> tuple[bool, list[str]]:
    """→ (всё ли подтверждено, какие числа и даты не найдены в результатах)."""
    unknown = [number for number in numbers_in(answer) if number not in allowed]
    return not unknown, unknown
