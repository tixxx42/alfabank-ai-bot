from collections import defaultdict

import pytest

from alfa_assistant.domain import Card, CashbackTerms, Category, LoyaltyProgram
from alfa_assistant.engine import (
    AccruedState, accrue, is_earning_op, loyalty_field, match_category, preview, replay,
)
from alfa_assistant.formatting import rub_to_kop


def card(**terms) -> Card:
    base = dict(card_id="c1", bank="Альфа-Банк", name="Тест-карта", tariff="alfa_debit_basic")
    base.update(terms)
    return Card.model_validate(base)


CAT = Category(name="Супермаркеты", mcc=["5411"], percent=5)
NO_PROGRAMS: dict = {}
X5 = {"X5": LoyaltyProgram(title="Лояльность X5", type_id="205", mcc=["5411"], percent=5)}


def test_category_percent_and_base_percent():
    with_cat = card(cashback=CashbackTerms(base_percent=1, selected_categories=[CAT]))
    assert match_category(with_cat, "5411") == CAT
    assert match_category(with_cat, "5812") is None
    assert preview(10000, "5411", with_cat, NO_PROGRAMS, AccruedState())[0].amount_k == 500
    assert preview(10000, "5812", with_cat, NO_PROGRAMS, AccruedState())[0].amount_k == 100
    assert preview(10000, None, with_cat, NO_PROGRAMS, AccruedState())[0].amount_k == 100  # без MCC — базовый


def test_zero_percent_gives_no_accrual():
    flat = card(cashback=CashbackTerms(base_percent=0))
    assert preview(10000, "5411", flat, NO_PROGRAMS, AccruedState()) == []


def test_monthly_cap_limits_category_cashback():
    capped = card(cashback=CashbackTerms(base_percent=1, monthly_cap=rub_to_kop(5000), selected_categories=[CAT]))
    state = AccruedState(category={"c1": rub_to_kop(4900)})
    (accrual,) = preview(rub_to_kop(5000), "5411", capped, NO_PROGRAMS, state)
    assert accrual.nominal_k == rub_to_kop(250) and accrual.amount_k == rub_to_kop(100)
    assert accrual.capped and accrual.cap_left_k == 0
    assert accrual.label == "Супермаркеты"

    # лимит исчерпан полностью — кэшбэка нет
    empty = AccruedState(category={"c1": rub_to_kop(5000)})
    assert preview(rub_to_kop(5000), "5411", capped, NO_PROGRAMS, empty)[0].amount_k == 0

    # базовый кэшбэк расходует отдельный лимит
    assert preview(10000, "5812", capped, NO_PROGRAMS, AccruedState(category={"c1": rub_to_kop(5000)}))[0].amount_k == 100


def test_base_cap_is_separate():
    both = card(cashback=CashbackTerms(base_percent=1, monthly_cap=rub_to_kop(5000), base_monthly_cap=rub_to_kop(100)))
    state = AccruedState(base={"c1": rub_to_kop(99)})
    (accrual,) = preview(rub_to_kop(1000), "5812", both, NO_PROGRAMS, state)
    assert accrual.nominal_k == rub_to_kop(10)
    assert accrual.amount_k == rub_to_kop(1)


def test_accrue_updates_state():
    with_cat = card(cashback=CashbackTerms(base_percent=1, selected_categories=[CAT]))
    state = AccruedState()
    accrue(10000, "5411", with_cat, NO_PROGRAMS, state)
    accrue(20000, "5812", with_cat, NO_PROGRAMS, state)
    assert state.category == {"c1": 500}
    assert state.base == {"c1": 200}


def test_loyalty_program_adds_bonus_for_linked_card():
    linked = card(cashback=CashbackTerms(base_percent=1), loyalty_links=["X5"])
    accruals = preview(10000, "5411", linked, X5, AccruedState())
    assert [a.program for a in accruals] == ["card:c1", "loyalty:X5"]
    assert [a.amount_k for a in accruals] == [100, 500]
    assert preview(10000, "5812", linked, X5, AccruedState())[0].program == "card:c1"  # чужой MCC
    # карта без привязки к X5 получает только свой кэшбэк
    plain = card(cashback=CashbackTerms(base_percent=1))
    assert [a.program for a in preview(10000, "5411", plain, X5, AccruedState())] == ["card:c1"]
    # а без своего кэшбэка и без привязки — ничего
    assert preview(10000, "5411", card(), X5, AccruedState()) == []

    total = loyalty_field(accruals)
    assert total.percent == 6 and total.amount.value == 600
    assert total.title == "базовый процент + Лояльность X5"
    assert loyalty_field([]) is None


def test_statement_cashback_equals_engine(ops, programs, profiles):
    """Кэшбэк в выписке — тот же, что заново считает движок по операциям месяца."""
    for pid, persona_ops in ops.items():
        cards = {c.card_id: c for c in profiles[pid].alfa_cards}
        state, month = AccruedState(), None
        for op in persona_ops:
            if op.month != month:
                state, month = AccruedState(), op.month
            expected = None
            if is_earning_op(op):
                active = {code: programs[code] for code in op.loyalty_programs}
                expected = loyalty_field(accrue(op.kop, op.mcc, cards[op.card_id], active, state))
            assert (op.loyalty.percent if op.loyalty else None) == (expected.percent if expected else None), (pid, op.id)
            assert (op.loyalty.amount.value if op.loyalty else 0) == (expected.amount.value if expected else 0), (pid, op.id)


def test_bonus_transactions_match_statement(snapshot, ops):
    for pid, data in snapshot.items():
        by_op = defaultdict(int)
        for t in data["bonus_transactions"]:
            by_op[t["reference"]] += t["cashbackAmount"]["value"]
        for op in ops[pid]:
            assert by_op[op.id] == (op.loyalty.amount.value if op.loyalty else 0), (pid, op.id)


def test_replay_returns_state_of_month_end(snapshot, ops, programs, profiles, months):
    pid = "pensioner"
    data = snapshot[pid]
    cards = {c.card_id: c for c in profiles[pid].alfa_cards}
    card_account = next(a["accountNumber"] for a in data["bonus_accounts"] if a["typeId"] == "301")
    op_month = {op.id: op.month for op in ops[pid]}
    for month in months:
        state = replay(ops[pid], cards, programs, month)
        expected = sum(
            t["cashbackAmount"]["value"] for t in data["bonus_transactions"]
            if t["bonusAccountNumber"] == card_account and op_month[t["reference"]] == month
        )
        assert state.category.get("alfa_1", 0) + state.base.get("alfa_1", 0) == expected
