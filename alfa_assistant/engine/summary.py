"""Сводка по кэшбэку: сколько накоплено, сколько ждёт выплаты и когда её ждать."""

from __future__ import annotations

from datetime import date

from ..dates import fmt_date, month_shift, payout_date
from ..domain import (
    BonusAccount, BonusAccountDetail, BonusPayment, CashbackForecast, CashbackStatistic, DatedAmount, OverallCashback, amt,
)
from ..formatting import view

SHOW_MONTHS = 4  # сколько последних месяцев показываем в графике начислений


def build_detail(account: BonusAccount, by_month: dict[str, int], as_of: date) -> BonusAccountDetail:
    """Собирает ответ /bonus-accounts/{id} из начислений по месяцам на дату демо-снимка."""
    current = as_of.strftime("%Y-%m")
    balance = active = interim = 0
    for month, value in by_month.items():
        if payout_date(month) <= as_of:
            balance += value
        elif month == current:
            interim += value
        else:
            active += value
    months = [month_shift(current, -i) for i in range(SHOW_MONTHS - 1, -1, -1)]
    return BonusAccountDetail(
        cashbackAccount=account,
        cashbackForecast=CashbackForecast(
            totalActivePeriodAmount=DatedAmount(amount=amt(active), payOutDate=payout_date(month_shift(current, -1)).isoformat()),
            totalIntermediatePeriodAmount=DatedAmount(amount=amt(interim), payOutDate=payout_date(current).isoformat()),
        ),
        cashbackStatistic=CashbackStatistic(payments=[
            BonusPayment(period=f"{m[5:7]}{m[:4]}", status="PAST" if payout_date(m) <= as_of else "FUTURE", amount=amt(by_month.get(m, 0)))
            for m in months
        ]),
        overallCashback=OverallCashback(amount=amt(sum(by_month.values())), description="кэшбэк за всё время"),
    )


def summarize(details: list[BonusAccountDetail]) -> dict:
    """Короткая сводка для ответа ассистента."""
    accounts = []
    next_active = next_interim = 0
    active_date = interim_date = ""
    for d in details:
        active, interim = d.cashbackForecast.totalActivePeriodAmount, d.cashbackForecast.totalIntermediatePeriodAmount
        active_date, interim_date = active.payOutDate, interim.payOutDate
        next_active += active.amount.value
        next_interim += interim.amount.value
        accounts.append({
            "program": d.cashbackAccount.typeDescription,
            "balance": view(d.cashbackAccount.balanceAmount.value),
            "awaiting_payout": view(active.amount.value),
            "payout_date": fmt_date(date.fromisoformat(active.payOutDate)),
            "accrued_this_month": view(interim.amount.value),
            "this_month_payout_date": fmt_date(date.fromisoformat(interim.payOutDate)),
            "total_ever": view(d.overallCashback.amount.value),
        })
    if next_active > 0:
        next_payout = {"amount": view(next_active), "date": fmt_date(date.fromisoformat(active_date))}
    elif next_interim > 0:
        next_payout = {"amount": view(next_interim), "date": fmt_date(date.fromisoformat(interim_date))}
    else:
        next_payout = {"amount": view(0), "date": ""}
    return {
        "accounts": accounts,
        "total_balance": view(sum(d.cashbackAccount.balanceAmount.value for d in details)),
        "next_payout": next_payout,
    }
