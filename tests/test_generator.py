from alfa_assistant.dates import payout_date
from alfa_assistant.domain import load_tariffs
from alfa_assistant.formatting import rub_to_kop
from alfa_assistant.generator.catalogs import BASE_PRODUCTS, STORES, generate_stores
from alfa_assistant.generator.operations import generate_all
from alfa_assistant.generator.personas import PERSONAS
from alfa_assistant.generator.reference import CASHBACK_MENU, MERCHANTS
from alfa_assistant.profiles import load_profile

K = rub_to_kop


def test_generator_is_deterministic(snapshot, today):
    assert generate_all(today) == snapshot
    assert generate_stores(today) == generate_stores(today)


def test_personas_follow_tz_ranges(snapshot, today, months):
    for pid, data in snapshot.items():
        ops = data["operations"]
        assert data["as_of"] == today.isoformat() and data["persona"] == pid
        assert 100 <= len(ops) <= 300, pid
        assert 3 <= sum(1 for o in ops if o["fee"]) <= 6, pid
        assert ops == sorted(ops, key=lambda o: o["dateTime"]), "операции идут по времени"
        assert len({o["id"] for o in ops}) == len(ops)
        assert all(f"{months[0]}-01" <= o["dateTime"][:10] <= today.isoformat() for o in ops)
        assert 100 <= sum(1 for o in ops if o["dateTime"][:7] in months) <= 300, "три полных месяца"
        for month in months:
            assert any(o["direction"] == "INCOME" and o["dateTime"][:7] == month for o in ops), (pid, month)


def test_only_masked_card_data(snapshot, profiles):
    for pid, data in snapshot.items():
        masked = {c.masked_pan for c in profiles[pid].alfa_cards}
        for op in data["operations"]:
            pan = op["sender"]["maskedCardNumber"]
            assert pan == "" or (pan in masked and "X" in pan), (pid, op["id"])
        for account in data["accounts"]:
            assert account["balance"]["amount"] > 0 and account["balance"]["currency"] == "RUR"
            assert len(account["number"]) == 20 and account["number"].isdigit()


def test_account_balance_never_drops_below_reserve(snapshot, profiles):
    reserve = {spec.id: spec.reserve for spec in PERSONAS}
    for pid, data in snapshot.items():
        accounts = {acc["number"]: acc["balance"]["amount"] for acc in data["accounts"]}
        cards = {c.card_id: c.account_number for c in profiles[pid].alfa_cards}
        balance = dict(accounts)  # остаток после последней операции
        lowest = min(balance.values())
        for op in reversed(data["operations"]):  # идём назад во времени и восстанавливаем остатки
            number = cards[op["card_id"]]
            delta = op["amount"]["value"] if op["direction"] == "INCOME" else -op["amount"]["value"] - (op["fee"] or 0)
            balance[number] -= delta
            lowest = min(lowest, balance[number])
        assert lowest >= reserve[pid], pid


def test_bonus_accounts_match_transactions(snapshot, today):
    for pid, data in snapshot.items():
        ops = data["operations"]
        op_month = {o["id"]: o["dateTime"][:7] for o in ops}
        total_ops = sum(o["loyalty"]["amount"]["value"] for o in ops if o["loyalty"])
        total_tx = sum(t["cashbackAmount"]["value"] for t in data["bonus_transactions"])
        assert total_ops == total_tx > 0
        numbers = {a["accountNumber"] for a in data["bonus_accounts"]}
        for account in data["bonus_accounts"]:
            own = [t for t in data["bonus_transactions"] if t["bonusAccountNumber"] == account["accountNumber"]]
            assert own, "счёт без начислений"
            paid = sum(t["cashbackAmount"]["value"] for t in own if payout_date(op_month[t["reference"]]) <= today)
            assert account["balanceAmount"]["value"] == paid
        assert {t["bonusAccountNumber"] for t in data["bonus_transactions"]} == numbers


def test_x5_bonuses_only_in_x5_stores(snapshot):
    """Карта пенсионерки привязана к X5: бонусы дают только «Перекрёсток» и «Пятёрочка», но не «Лавка»."""
    ops = snapshot["pensioner"]["operations"]
    groceries = [o for o in ops if o["mcc"] == "5411" and o["loyalty"]]
    assert groceries
    for op in groceries:
        is_x5_store = op["title"].startswith(("PEREKRESTOK", "PYATEROCHKA"))
        assert ("X5" in op["loyalty_programs"]) == is_x5_store, op["title"]
        assert ("X5" in op["loyalty"]["title"]) == is_x5_store, op["title"]
    x5_ops = [o for o in groceries if "X5" in o["loyalty"]["title"]]
    assert all(o["loyalty"]["percent"] == 6 for o in x5_ops)  # 1% базовый + 5% X5


def test_personas_have_avoidable_fees(snapshot):
    """«Упущенные выгоды»: комиссии, которых можно было избежать, есть у каждой персоны (3–6 операций)."""
    expected = {
        "student": {"card_transfer"},  # по СБП такой перевод был бы бесплатным
        "couple": {"sbp_transfer", "cash_other_atm", "card_transfer"},  # сняли больше 100 000 ₽ в чужих банкоматах за месяц
        "pensioner": {"card_transfer"},
        "multibank": {"card_transfer", "sbp_transfer"},
    }
    for pid, kinds in expected.items():
        assert {o["kind"] for o in snapshot[pid]["operations"] if o["fee"]} == kinds, pid


def test_cash_fees_follow_real_tariffs(snapshot, months):
    """По реальному тарифу Альфы в чужих банкоматах бесплатно до 100 000 ₽ в месяц: комиссия — только у пары, которая сняла больше."""
    alfa = load_tariffs()["alfa_debit_basic"].cash_other_atm
    assert alfa.free_per_month == K(100000) and alfa.fee_percent == 1.99 and alfa.fee_min == K(199)
    for pid, data in snapshot.items():
        for op in data["operations"]:
            if op["kind"] == "cash_other_atm":
                assert op["terminal"]["name"] in ("SBERBANK ATM 2211", "VTB ATM 1093", "T-BANK ATM 5520")
                if pid != "couple":
                    assert op["fee"] == 0, (pid, op["id"])
    heavy = [op for op in snapshot["couple"]["operations"] if op["kind"] == "cash_other_atm" and op["dateTime"][:7] == months[1]]
    assert [op["amount"]["value"] for op in heavy] == [K(60000), K(60000)]
    assert [op["fee"] for op in heavy] == [0, K(1194)]  # 1,99% от второго снятия: лимит 100 000 ₽ уже исчерпан


def test_couple_has_few_big_purchases(snapshot):
    big = [o for o in snapshot["couple"]["operations"] if o["kind"] == "purchase" and o["amount"]["value"] >= K(60000)]
    assert 1 <= len(big) <= 3


def test_store_catalogs_follow_tz_rules(catalogs, today):
    assert 60 <= len(BASE_PRODUCTS) <= 100
    assert set(catalogs) == set(STORES)
    for store, catalog in catalogs.items():
        products = catalog["products"]
        assert catalog["as_of"] == today.isoformat() and catalog["mcc"] == "5411"
        assert 0.80 <= len({p["base_key"] for p in products}) / len(BASE_PRODUCTS) <= 1.0
        out = sum(1 for p in products if not p["in_stock"])
        assert round(len(products) * 0.03) <= out <= round(len(products) * 0.05) + 1
        assert 5 <= len(catalog["promotions"]) <= 10
        dated = [p for p in catalog["promotions"] if "valid_to" in p]
        assert any(p["valid_to"] < today.isoformat() for p in dated), "есть закончившаяся акция"
        assert any(p["valid_from"] > today.isoformat() for p in dated), "есть будущая акция"
        assert all(p["price"] % 10 == 0 and p["price"] > 0 for p in products)

    # цены одного товара в разных магазинах отличаются на 5–25%
    common = [None] * len(catalogs)
    for i, catalog in enumerate(catalogs.values()):
        common[i] = {p["base_key"]: p["price"] for p in catalog["products"]}
    shared_keys = set.intersection(*(set(c) for c in common))
    ratios = [max(c[k] for c in common) / min(c[k] for c in common) for k in shared_keys]
    assert 1.05 <= sum(ratios) / len(ratios) <= 1.25


def test_store_delivery_matches_tz_table(catalogs):
    table = {store: (c["delivery"]["fee"], c["delivery"]["free_from"], c["delivery"]["min_order"]) for store, c in catalogs.items()}
    assert table == {"perekrestok": (19900, 150000, 50000), "lavka": (9900, 100000, None), "samokat": (14900, 80000, 30000)}
    assert catalogs["perekrestok"]["bank_offers"][0]["program"] == "X5"
    assert all(MERCHANTS[m].loyalty == ("X5",) for m in ("perekrestok", "pyaterochka"))


def test_persona_references_are_consistent(snapshot, profiles, tariffs):
    for spec in PERSONAS:
        assert all(p.merchant in MERCHANTS for p in spec.patterns), spec.id
        assert all(big.merchant in MERCHANTS for big in spec.big_purchases), spec.id
        assert profiles[spec.id].card(spec.default_card) is not None, spec.id
        for card in profiles[spec.id].cards:
            assert card.tariff in tariffs, (spec.id, card.card_id)


def test_card_menus_match_reference_and_do_not_overlap():
    all_mcc = [mcc for mcc_list in CASHBACK_MENU.values() for mcc in mcc_list]
    assert len(all_mcc) == len(set(all_mcc)), "MCC не пересекаются между категориями"
    for spec in PERSONAS:
        for card in load_profile(spec.id).cards:
            menu = {c.name: tuple(c.mcc) for c in card.cashback.available_categories_next_month}
            if not menu:
                continue
            assert menu == CASHBACK_MENU, (spec.id, card.card_id)
            assert card.cashback.choose_count == len(card.cashback.selected_categories)
            for selected in card.cashback.selected_categories:
                assert tuple(selected.mcc) == menu[selected.name]


def test_fee_events_use_limit_logic(ops, months):
    """У пары вторая операция СБП в месяце выходит за бесплатный лимит — и несёт комиссию."""
    found = False
    for month in months:
        sbp = [op for op in ops["couple"] if op.kind == "sbp_transfer" and op.month == month]
        if len(sbp) == 2:
            assert sbp[0].fee == 0 and sbp[1].fee == K(350)
            found = True
    assert found
