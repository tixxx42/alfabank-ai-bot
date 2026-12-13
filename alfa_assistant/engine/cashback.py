"""Кэшбэк по операциям: категории карты, месячные лимиты и программы лояльности.

Модель демо-карт:
- MCC попал в выбранную категорию карты — процент категории, иначе базовый процент карты;
- кэшбэк по категориям за месяц ограничен monthly_cap, базовый — base_monthly_cap (если задан);
- карта может быть привязана к программе лояльности (например, X5): покупка в её MCC даёт отдельные бонусы.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from decimal import Decimal

from ..domain import Card, Category, Loyalty, LoyaltyProgram, Operation, amt
from ..formatting import apply_percent

BASE = "базовый процент"


def is_earning_op(op: Operation) -> bool:
    """Покупка по карте, за которую бывает кэшбэк (переводы и наличные не считаются)."""
    return op.direction == "EXPENSE" and op.kind == "purchase" and op.card_id is not None and bool(op.mcc)


def match_category(card: Card, mcc: str | None) -> Category | None:
    for cat in card.cashback.selected_categories:
        if mcc and mcc in cat.mcc:
            return cat
    return None


@dataclass(frozen=True)
class Accrual:
    program: str  # "card:<card_id>" или "loyalty:<код программы>"
    label: str  # категория, «базовый процент» или название программы
    percent: Decimal
    nominal_k: int  # сколько было бы без лимита
    amount_k: int  # сколько реально начислится
    bucket: str = "category"  # category | base | program — какой лимит месяца расходует начисление
    cap_left_k: int | None = None  # сколько лимита останется после операции; None — лимита нет

    @property
    def capped(self) -> bool:
        return self.amount_k < self.nominal_k


@dataclass
class AccruedState:
    """Сколько уже начислено в текущем месяце по каждому лимиту."""

    category: dict[str, int] = field(default_factory=dict)  # card_id → кэшбэк по категориям
    base: dict[str, int] = field(default_factory=dict)  # card_id → базовый кэшбэк
    program: dict[str, int] = field(default_factory=dict)  # "loyalty:<код>" → бонусы

    def used(self, bucket: str, key: str) -> int:
        store = {"category": self.category, "base": self.base, "program": self.program}[bucket]
        return store.get(key, 0)


def _make(program: str, label: str, percent, amount_k: int, cap: int | None, used_k: int, bucket: str) -> Accrual | None:
    percent = Decimal(str(percent))
    if percent == 0:
        return None
    nominal = apply_percent(amount_k, percent)
    actual = nominal if cap is None else min(nominal, max(cap - used_k, 0))
    left = None if cap is None else max(cap - used_k - actual, 0)
    return Accrual(program, label, percent, nominal, actual, bucket, left)


def preview(
    amount_k: int, mcc: str | None, card: Card, programs: dict[str, LoyaltyProgram], state: AccruedState
) -> list[Accrual]:
    """Начисления за покупку с учётом уже начисленного в этом месяце; состояние не меняет.

    programs — программы лояльности, действующие у этого магазина (не все программы клиента).
    """
    cat = match_category(card, mcc)
    if cat:
        main = _make(f"card:{card.card_id}", cat.name, cat.percent, amount_k, card.cashback.monthly_cap, state.used("category", card.card_id), "category")
    else:
        main = _make(f"card:{card.card_id}", BASE, card.cashback.base_percent, amount_k, card.cashback.base_monthly_cap, state.used("base", card.card_id), "base")
    out = [main] if main else []
    for code in card.loyalty_links:
        prog = programs.get(code)
        if prog is None or mcc not in prog.mcc:
            continue
        bonus = _make(f"loyalty:{code}", prog.title, prog.percent, amount_k, prog.monthly_cap, state.used("program", f"loyalty:{code}"), "program")
        if bonus:
            out.append(bonus)
    return out


def commit(state: AccruedState, card: Card, accruals: Iterable[Accrual]) -> None:
    for a in accruals:
        if a.bucket == "program":
            state.program[a.program] = state.program.get(a.program, 0) + a.amount_k
        else:
            store = state.category if a.bucket == "category" else state.base
            store[card.card_id] = store.get(card.card_id, 0) + a.amount_k


def accrue(amount_k: int, mcc: str | None, card: Card, programs: dict[str, LoyaltyProgram], state: AccruedState) -> list[Accrual]:
    out = preview(amount_k, mcc, card, programs, state)
    commit(state, card, out)
    return out


def replay(operations: Iterable[Operation], cards: dict[str, Card], programs: dict[str, LoyaltyProgram], month: str) -> AccruedState:
    """Прокручивает операции месяца по времени и возвращает состояние лимитов на конец месяца."""
    state = AccruedState()
    for op in sorted(operations, key=lambda o: o.dateTime):
        if op.month == month and is_earning_op(op) and op.card_id in cards:
            active = {code: programs[code] for code in op.loyalty_programs if code in programs}
            accrue(op.kop, op.mcc, cards[op.card_id], active, state)
    return state


def loyalty_field(accruals: Iterable[Accrual]) -> Loyalty | None:
    """Поле loyalty операции: так кэшбэк выглядит в выписке."""
    items = list(accruals)
    if not items:
        return None
    percent = sum((a.percent for a in items), Decimal(0))
    return Loyalty(title=" + ".join(a.label for a in items), percent=float(percent), amount=amt(sum(a.amount_k for a in items)))
