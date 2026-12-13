"""Какой картой платить: ранжируем карты пользователя по кэшбэку с конкретной покупкой."""

from __future__ import annotations

from decimal import Decimal

from ..domain import ALFA_BANK, Card, LoyaltyProgram
from ..formatting import pct_view, view
from .cashback import AccruedState, preview

OTHER_BANK_NOTE = "По карте другого банка трат не видно — считаем, что месячный лимит кэшбэка ещё не использован."
ROW_FIELDS = ("card_id", "bank", "name", "cashback", "percent", "parts", "cap_left", "note")


def card_rows(amount_k: int, mcc: str | None, cards: list[Card], state: AccruedState, programs: dict[str, LoyaltyProgram]) -> list[dict]:
    """Кэшбэк с покупки по каждой карте, от лучшей к худшей."""
    rows = []
    for card in cards:
        accruals = preview(amount_k, mcc, card, programs, state)
        caps_left = [a.cap_left_k for a in accruals if a.cap_left_k is not None]
        row = {
            "card_id": card.card_id,
            "bank": card.bank,
            "name": card.name,
            "cashback": view(sum(a.amount_k for a in accruals)),
            "percent": pct_view(sum((a.percent for a in accruals), Decimal(0))) if accruals else None,
            "parts": [
                {
                    "label": a.label,
                    "percent": pct_view(a.percent),
                    "amount": view(a.amount_k),
                    "capped": a.capped,
                    "would_be_without_cap": view(a.nominal_k),
                }
                for a in accruals
            ],
            "cap_left": view(min(caps_left)) if caps_left else None,
        }
        if not card.is_alfa:
            row["note"] = OTHER_BANK_NOTE
        rows.append(row)
    rows.sort(key=lambda r: (-r["cashback"]["kop"], r["bank"] != ALFA_BANK, r["name"]))
    return rows


def best_card(
    amount_k: int,
    mcc: str | None,
    cards: list[Card],
    state: AccruedState,
    programs: dict[str, LoyaltyProgram],
    baseline_card_id: str | None = None,
) -> dict:
    """Лучший вариант плюс сравнение с baseline — картой, которой пользователь платит обычно."""
    rows = card_rows(amount_k, mcc, cards, state, programs)
    baseline = next((r for r in rows if r["card_id"] == baseline_card_id), None) or rows[-1]
    return {
        "best": rows[0],
        "ranking": rows,
        "baseline": {"name": baseline["name"], "cashback": baseline["cashback"]},
        "saving_vs_baseline": view(rows[0]["cashback"]["kop"] - baseline["cashback"]["kop"]),
    }
