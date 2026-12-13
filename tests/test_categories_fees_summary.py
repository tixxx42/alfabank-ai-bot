from collections import defaultdict
from datetime import date

from alfa_assistant.dates import payout_date
from alfa_assistant.domain import BonusAccount, Card, CashbackTerms, Category, FeeRule, Operation, Tariff, amt
from alfa_assistant.engine import calc_fee, check_fee, limits_payload, month_usage, recommend
from alfa_assistant.engine.summary import build_detail, summarize
from alfa_assistant.formatting import rub_to_kop

K = rub_to_kop


def _op(mcc, kop, month="2026-10", card_id="c1"):
    return Operation(id=f"{mcc}{kop}", dateTime=f"{month}-10T12:00:00.00Z", title="x", amount=amt(kop), mcc=mcc,
                     category=None, direction="EXPENSE", card_id=card_id)


MENU = [
    Category(name="Кафе и рестораны", mcc=["5812", "5814"], percent=5),
    Category(name="Такси", mcc=["4121"], percent=7),
    Category(name="Супермаркеты", mcc=["5411"], percent=5),
    Category(name="Аптеки", mcc=["5912"], percent=5),
]


def _card(selected, cap=None, choose=3, base=1):
    return Card(card_id="c1", bank="Альфа-Банк", name="Тест-карта", tariff="alfa_debit_basic",
                cashback=CashbackTerms(base_percent=base, monthly_cap=cap, selected_categories=selected,
                                       available_categories_next_month=MENU, choose_count=choose))


MONTHS = ["2026-09", "2026-10", "2026-11"]


def _ops(*items):
    """items: (mcc, сумма в рублях в месяц) — одинаковая сумма в каждый из трёх месяцев."""
    return [_op(mcc, K(rub), month) for mcc, rub in items for month in MONTHS]


def test_recommend_picks_most_profitable_categories():
    # Кафе 12 000 ₽ × 5% = 600, Такси 5 000 ₽ × 7% = 350, Супермаркеты 4 000 ₽ × 5% = 200, Аптеки 1 000 ₽ × 5% = 50
    ops = _ops(("5812", 12000), ("4121", 5000), ("5411", 4000), ("5912", 1000))
    current = [Category(name="Аптеки", mcc=["5912"], percent=5)]
    result = recommend(ops, _card(current), MONTHS)

    assert [c["category"] for c in result["recommend"]] == ["Кафе и рестораны", "Такси", "Супермаркеты"]
    assert result["recommend"][0]["spend_per_month"]["rub"].startswith("12\u202f000")
    assert result["recommend"][0]["cashback_per_month"]["kop"] == K(600)
    assert result["total_per_month"]["kop"] == K(1150)
    assert result["current_total_per_month"]["kop"] == K(50)
    assert result["gain_per_month"]["kop"] == K(1100)
    assert result["gain_per_year"]["kop"] == K(13200)
    assert result["add"] == ["Кафе и рестораны", "Такси", "Супермаркеты"] and result["drop"] == ["Аптеки"]
    assert result["other_options"][0]["category"] == "Аптеки"
    assert result["period"] == "сентябрь\u202f–\u202fноябрь 2026"


def test_recommend_respects_choose_count_and_shared_cap():
    ops = _ops(("5812", 12000), ("4121", 5000), ("5411", 4000))
    two = recommend(ops, _card([], cap=K(800), choose=2), MONTHS)
    assert len(two["recommend"]) == 2
    # 600 + 350 = 950, но категории карты делят один лимит 800 ₽
    assert two["total_per_month"]["kop"] == K(800)
    assert [c["category"] for c in two["recommend"]] == ["Кафе и рестораны", "Такси"]
    assert two["monthly_cap"]["kop"] == K(800)


def test_recommend_none_without_category_program():
    assert recommend([], _card([], choose=0), MONTHS) is None
    assert recommend([], _card([], choose=3), MONTHS) is not None


def test_recommend_only_counts_this_card_and_full_months():
    ops = _ops(("5812", 12000)) + [_op("4121", K(99999), card_id="other")] + [_op("4121", K(99999), month="2026-12")]
    result = recommend(ops, _card([]), MONTHS)
    assert [c["category"] for c in result["recommend"]] == ["Кафе и рестораны"]


def test_recommend_on_demo_data(ops, profiles, months):
    result = recommend(ops["student"], profiles["student"].card("alfa_1"), months)
    assert "Кафе и рестораны" in result["add"] and "Такси" in result["add"]
    assert result["gain_per_month"]["kop"] > 0


# ---- fees ----

ALFA = Tariff.model_validate({
    "bank": "Альфа-Банк", "source": "test", "as_of": "2026-12-01",
    "transfers_other_bank_sbp": {"free_per_month": K(100000), "fee_percent_after": 0.5, "fee_min": 0, "fee_max": K(1500)},
    "transfers_by_card_number": {"fee_percent": 1.5, "fee_min": K(30)},
    "cash_own_atm": {"fee": 0},
    "cash_other_atm": {"free_per_month": 0, "fee_percent": 1, "fee_min": K(199)},
})


def test_fee_free_within_month_limit():
    res = calc_fee(ALFA.transfers_other_bank_sbp, K(30000), K(20000))
    assert (res.fee_k, res.free_rest_k, res.over_limit_k) == (0, K(80000), 0)
    assert calc_fee(ALFA.transfers_other_bank_sbp, K(80000), K(20000)).fee_k == 0  # ровно в остаток


def test_fee_after_limit_is_percent_of_whole_amount():
    res = calc_fee(ALFA.transfers_other_bank_sbp, K(70000), K(60000))
    assert res.over_limit_k == K(30000) and res.base_k == K(70000)
    assert res.fee_k == K(350)


def test_fee_min_and_max():
    assert calc_fee(ALFA.transfers_other_bank_sbp, K(500000), K(100000)).fee_k == K(1500)  # 0,5% = 2000, но максимум 1500
    assert calc_fee(ALFA.transfers_by_card_number, K(1000), 0).fee_k == K(30)  # 1,5% = 15, минимум 30
    assert calc_fee(ALFA.transfers_by_card_number, K(30000), 0).fee_k == K(450)
    assert calc_fee(ALFA.cash_other_atm, K(5000), 0).fee_k == K(199)  # 1% = 50 → минимум
    assert calc_fee(ALFA.cash_other_atm, K(50000), 0).fee_k == K(500)
    assert calc_fee(ALFA.cash_other_atm, K(30000), 0).fee_k == K(300)  # бесплатного лимита нет


def test_fee_flat_and_excess_only():
    assert calc_fee(ALFA.cash_own_atm, K(50000), K(999999)).fee_k == 0
    rule = FeeRule(free_per_month=K(10000), fee_percent=1, on_excess_only=True)
    assert calc_fee(rule, K(10000), K(5000)).fee_k == K(50)  # процент только с превышения 5 000 ₽


def test_fee_rule_accepts_tz_field_names():
    rule = FeeRule.model_validate({"free_per_month": 100, "fee_percent_after": 0.5, "fee_max": 1500})
    assert rule.fee_percent == 0.5 and rule.fee_max == 1500
    assert FeeRule.model_validate({"fee": 0}).flat_fee == 0


def test_check_fee_ranks_options_and_flags_other_banks():
    cards = [
        Card(card_id="alfa_1", bank="Альфа-Банк", name="Альфа-Карта", tariff="alfa"),
        Card(card_id="sber_1", bank="СберБанк", name="СберКарта", tariff="alfa"),
    ]
    result = check_fee(K(50000), ["cash_own_atm", "cash_other_atm"], cards, {"alfa": ALFA}, {})
    assert [o["fee"]["kop"] for o in result["options"]] == [0, 0, K(500), K(500)]
    assert result["best"]["kind"] == "cash_own_atm" and result["best"]["card"] == "Альфа-Карта"
    other = next(o for o in result["options"] if o["card"] == "СберКарта" and o["kind"] == "cash_other_atm")
    assert "не виден" in other["note"]
    no_fee = result["best"]
    assert no_fee["free_limit_per_month"] is None and no_fee["why"] == "Без комиссии по тарифу"

    # 1 000 ₽ × 1,5% = 15 ₽, но минимум по тарифу 30 ₽
    minimal = check_fee(K(1000), ["card_transfer"], cards[:1], {"alfa": ALFA}, {})["best"]
    assert minimal["fee"]["kop"] == K(30)
    assert minimal["why"].replace("\u202f", " ") == "По проценту вышло бы 15 ₽, но минимум по тарифу — 30 ₽"


def test_check_fee_explains_limit_rest():
    cards = [Card(card_id="alfa_1", bank="Альфа-Банк", name="Альфа-Карта", tariff="alfa")]
    result = check_fee(K(30000), ["sbp_transfer", "card_transfer"], cards, {"alfa": ALFA}, {("alfa_1", "sbp_transfer"): K(90000)})
    sbp, by_card = result["options"]
    assert sbp["kind"] == "sbp_transfer" and sbp["fee"]["kop"] == K(150)  # остаток 10 000 ₽
    assert by_card["fee"]["kop"] == K(450)
    assert result["best"]["kind"] == "sbp_transfer"
    assert sbp["used_this_month"]["kop"] == K(90000) and sbp["rest"]["kop"] == K(10000)


def test_limits_payload_and_month_usage():
    payload = limits_payload(ALFA, {"sbp_transfer": K(25000), "cash_other_atm": K(5000)})
    sbp = payload["month"]["transfers"]["limits"]["sbpToOtherBank"]
    assert sbp["max"]["value"] == K(100000) and sbp["turnover"]["value"] == K(25000) and sbp["rest"]["value"] == K(75000)
    own = payload["month"]["cashWithdrawals"]["limits"]["atmWithdrawals"]
    assert own["rest"]["value"] == own["max"]["value"]  # без лимита
    assert payload["oneTime"] == {} and payload["day"] == {}

    transfer = Operation(id="t", dateTime="2026-12-03T10:00:00.00Z", title="Перевод", amount=amt(K(30000)),
                         category=None, direction="EXPENSE", kind="sbp_transfer", card_id="alfa_1")
    cash = transfer.model_copy(update={"id": "c", "kind": "cash_other_atm", "amount": amt(K(5000))})
    other_month = transfer.model_copy(update={"id": "o", "dateTime": "2026-11-30T10:00:00.00Z"})
    income = transfer.model_copy(update={"id": "i", "direction": "INCOME", "kind": "income"})
    assert month_usage([transfer, cash, other_month, income], "2026-12", "alfa_1") == {"sbp_transfer": K(30000), "cash_other_atm": K(5000)}


def test_tbank_small_atm_withdrawal_is_not_free(tariffs):
    """Реальный тариф Т-Банка: в чужих банкоматах бесплатно только от 5 000 ₽ за операцию и до 100 000 ₽ за период."""
    rule = tariffs["tbank_debit"].cash_other_atm
    small = calc_fee(rule, K(3000), 0)
    assert small.fee_k == K(190) and small.small_operation
    assert calc_fee(rule, K(10000), 0).fee_k == 0
    assert calc_fee(rule, K(60000), K(90000)).fee_k == K(1000)  # 2% только с превышения в 50 000 ₽


def test_tariffs_carry_sources(tariffs):
    for key, tariff in tariffs.items():
        assert tariff.source.startswith(("alfabank.ru", "tbank.ru", "sberbank.ru", "vtb.ru")), key
        assert tariff.as_of == "2026-12-02" and tariff.notes, key


def test_generated_fees_match_tariffs(ops, tariffs, profiles):
    for pid, persona_ops in ops.items():
        cards = {c.card_id: c for c in profiles[pid].alfa_cards}
        used, month = defaultdict(int), None
        for op in persona_ops:
            if op.month != month:
                used, month = defaultdict(int), op.month
            if op.kind in ("sbp_transfer", "card_transfer", "cash_own_atm", "cash_other_atm"):
                rule = tariffs[cards[op.card_id].tariff].rule(op.kind)
                assert op.fee == calc_fee(rule, op.kop, used[(op.card_id, op.kind)]).fee_k, (pid, op.id)
                used[(op.card_id, op.kind)] += op.kop


# ---- summary ----


def test_bonus_detail_periods_around_demo_date(today):
    # баланс счёта хранится в данных мока (сентябрь и октябрь уже выплачены: 100 + 200 ₽)
    account = BonusAccount(accountNumber="1", typeDescription="Кэшбэк", typeId="301", balanceAmount=amt(K(300)))
    by_month = {"2026-09": K(100), "2026-10": K(200), "2026-11": K(350), "2026-12": K(12)}
    detail = build_detail(account, by_month, today)
    assert detail.cashbackAccount.balanceAmount.value == K(300)
    assert detail.cashbackForecast.totalActivePeriodAmount.amount.value == K(350)  # ноябрь ждёт выплаты
    assert detail.cashbackForecast.totalActivePeriodAmount.payOutDate == payout_date("2026-11").isoformat()
    assert detail.cashbackForecast.totalIntermediatePeriodAmount.amount.value == K(12)  # декабрь копится
    assert detail.cashbackForecast.totalIntermediatePeriodAmount.payOutDate == payout_date("2026-12").isoformat()
    assert detail.overallCashback.amount.value == K(662)
    statuses = {p.period: p.status for p in detail.cashbackStatistic.payments}
    assert statuses == {"092026": "PAST", "102026": "PAST", "112026": "FUTURE", "122026": "FUTURE"}

    summary = summarize([detail])
    assert summary["total_balance"]["kop"] == K(300)
    assert summary["next_payout"]["amount"]["kop"] == K(350)
    assert summary["next_payout"]["date"] == "7 декабря 2026"


def test_summary_active_period_in_january(today):
    account = BonusAccount(accountNumber="1", typeDescription="Кэшбэк", typeId="301", balanceAmount=amt(0))
    summary = summarize([build_detail(account, {"2026-12": K(20)}, date(2027, 1, 1))])
    # 1 января декабрьские начисления ещё не выплачены — это активный период, а не текущий месяц
    assert summary["next_payout"]["amount"]["kop"] == K(20)
    assert summary["next_payout"]["date"] == "5 января 2027"
    assert summary["accounts"][0]["accrued_this_month"]["kop"] == 0
