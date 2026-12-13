"""Деньги и проценты: внутри всё в копейках (int), в рубли превращаем только при выводе."""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal

MINOR_UNITS = 100
CURRENCY = "RUR"
NNBSP = "\u202f"  # узкий неразрывный пробел — так банк отбивает разряды числа и знак рубля (редполитика дизайн-системы)


def amount(value_k: int) -> dict:
    """Сумма в формате Альфы: {value, currency, minorUnits}; value — в копейках."""
    return {"value": int(value_k), "currency": CURRENCY, "minorUnits": MINOR_UNITS}


def rub_to_kop(rub) -> int:
    """Рубли → копейки; принимает число или строку."""
    return int((Decimal(str(rub)) * MINOR_UNITS).to_integral_value(rounding=ROUND_HALF_UP))


def apply_percent(amount_k: int, percent) -> int:
    """amount_k × percent / 100 с округлением до копейки (половина — вверх)."""
    return int((Decimal(int(amount_k)) * Decimal(str(percent)) / MINOR_UNITS).to_integral_value(rounding=ROUND_HALF_UP))


def fmt_int(n: int) -> str:
    """Целое с разрядами по три цифры: 1 244 400 (разделитель — узкий неразрывный пробел)."""
    return f"{int(n):,}".replace(",", NNBSP)


def fmt_rub(k: int) -> str:
    """Копейки → рубли строкой: «1 244 ₽», «89,90 ₽»; отрицательные — со знаком минус."""
    sign = "−" if k < 0 else ""
    rub, kop = divmod(abs(int(k)), MINOR_UNITS)
    text = fmt_int(rub)
    if kop:
        text += f",{kop:02d}"
    return f"{sign}{text}{NNBSP}₽"


def fmt_pct(percent) -> str:
    return format(Decimal(str(percent)).normalize(), "f").replace(".", ",") + "%"


def view(k: int) -> dict:
    """Сумма для результата инструмента: копейки для расчётов и готовая строка для ответа."""
    return {"kop": int(k), "rub": fmt_rub(k)}


def pct_view(percent) -> dict:
    return {"percent": float(percent), "text": fmt_pct(percent)}
