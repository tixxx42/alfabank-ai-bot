"""Подбор категорий кэшбэка на следующий месяц по истории трат."""

from __future__ import annotations

from collections import defaultdict

from ..dates import fmt_period
from ..domain import Card, Category, Operation
from ..formatting import apply_percent, pct_view, view
from .cashback import is_earning_op


def _avg_spend_by_mcc(operations, card: Card, months: list[str]) -> dict[str, int]:
    spend: dict[str, int] = defaultdict(int)
    for op in operations:
        if op.card_id == card.card_id and op.month in months and is_earning_op(op):
            spend[op.mcc] += op.kop
    return {mcc: total // len(months) for mcc, total in spend.items()}


def _evaluate(cat: Category, avg_spend: dict[str, int], cap: int | None) -> dict:
    spend = sum(avg_spend.get(mcc, 0) for mcc in cat.mcc)
    nominal = apply_percent(spend, cat.percent)
    cashback = nominal if cap is None else min(nominal, cap)
    return {
        "category": cat.name,
        "percent": pct_view(cat.percent),
        "spend_per_month": view(spend),
        "cashback_per_month": view(cashback),
        "capped": cashback < nominal,
        "_cashback_k": cashback,
    }


def _total(items: list[dict], cap: int | None) -> int:
    # Категории одной карты делят один месячный лимит.
    total = sum(item["_cashback_k"] for item in items)
    return total if cap is None else min(total, cap)


def recommend(operations, card: Card, months: list[str]) -> dict | None:
    """Лучшие категории на следующий месяц против текущего выбора. None — у карты нет выбора категорий."""
    terms = card.cashback
    if terms.choose_count <= 0 or not terms.available_categories_next_month:
        return None
    avg_spend = _avg_spend_by_mcc(operations, card, months)
    cap = terms.monthly_cap
    menu = [_evaluate(cat, avg_spend, cap) for cat in terms.available_categories_next_month]
    menu.sort(key=lambda c: (-c["_cashback_k"], -c["spend_per_month"]["kop"], c["category"]))

    best = [c for c in menu if c["_cashback_k"] > 0][: terms.choose_count]
    current = [_evaluate(cat, avg_spend, cap) for cat in terms.selected_categories]
    total_best = _total(best, cap)
    total_current = _total(current, cap)
    best_names = {c["category"] for c in best}
    current_names = {c["category"] for c in current}
    return {
        "card": {"name": card.name, "bank": card.bank},
        "choose_count": terms.choose_count,
        "period": fmt_period(months),
        "monthly_cap": view(cap) if cap is not None else None,
        "recommend": [{k: v for k, v in c.items() if k != "_cashback_k"} for c in best],
        "total_per_month": view(total_best),
        "current": [{k: v for k, v in c.items() if k != "_cashback_k"} for c in current],
        "current_total_per_month": view(total_current),
        "gain_per_month": view(total_best - total_current),
        "gain_per_year": view((total_best - total_current) * 12),
        # в порядке выгодности, а не по алфавиту — так проще читать в ответе
        "keep": [c["category"] for c in best if c["category"] in current_names],
        "add": [c["category"] for c in best if c["category"] not in current_names],
        "drop": [c["category"] for c in current if c["category"] not in best_names],
        "other_options": [
            {k: v for k, v in c.items() if k != "_cashback_k"}
            for c in [c for c in menu if c["_cashback_k"] > 0 and c["category"] not in best_names][:3]
        ],
    }
