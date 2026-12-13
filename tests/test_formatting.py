from decimal import Decimal

import pytest

from alfa_assistant.dates import fmt_period, month_days, month_shift, payout_date
from alfa_assistant.formatting import apply_percent, fmt_pct, fmt_rub, rub_to_kop, view

N = "\u202f"  # узкий неразрывный пробел: банк отбивает им разряды числа и знак рубля


@pytest.mark.parametrize("kop, text", [
    (0, f"0{N}₽"),
    (124400, f"1{N}244{N}₽"),
    (8990, f"89,90{N}₽"),
    (100500, f"1{N}005{N}₽"),
    (123456789, f"1{N}234{N}567,89{N}₽"),
    (-19900, f"−199{N}₽"),  # отрицательная сумма — со знаком минус U+2212, слитно с числом
])
def test_fmt_rub(kop, text):
    assert fmt_rub(kop) == text


def test_rub_to_kop_accepts_strings_and_decimals():
    assert rub_to_kop(199) == 19900
    assert rub_to_kop("89.90") == 8990
    assert rub_to_kop(Decimal("0.5")) == 50


def test_apply_percent_rounds_half_up_to_kopeck():
    assert apply_percent(124400, 5) == 6220
    assert apply_percent(9999, 1.5) == 150  # 149,985 → 150
    assert apply_percent(101, 50) == 51  # 50,5 → вверх
    assert apply_percent(5000000, 0.5) == 25000


@pytest.mark.parametrize("percent, text", [(5, "5%"), (0.5, "0,5%"), (10, "10%"), (100, "100%"), (Decimal("1.50"), "1,5%")])
def test_fmt_pct(percent, text):
    assert fmt_pct(percent) == text


def test_view_keeps_both_forms():
    assert view(124400) == {"kop": 124400, "rub": f"1{N}244{N}₽"}


def test_month_helpers():
    assert month_shift("2026-12", -1) == "2026-11"
    assert month_shift("2026-01", -1) == "2025-12"
    assert month_days("2026-02") == 28
    assert month_days("2026-12") == 31
    # интервал — среднее тире с узкими неразрывными пробелами по обе стороны
    assert fmt_period(["2026-09", "2026-10", "2026-11"]) == f"сентябрь{N}–{N}ноябрь 2026"
    assert fmt_period(["2026-11", "2026-12", "2027-01"]) == f"ноябрь 2026{N}–{N}январь 2027"


def test_payout_date_moves_weekend_to_monday():
    assert payout_date("2026-11").isoformat() == "2026-12-07"  # 5 декабря — суббота
    assert payout_date("2026-12").isoformat() == "2027-01-05"  # вторник
    assert payout_date("2026-09").isoformat() == "2026-10-05"
