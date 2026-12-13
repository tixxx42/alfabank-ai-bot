from alfa_assistant.domain import Card, CashbackTerms, Category, LoyaltyProgram
from alfa_assistant.engine import AccruedState, best_card, card_rows, compare_baskets

X5 = {"X5": LoyaltyProgram(title="Лояльность X5", type_id="205", mcc=["5411"], percent=5)}
X5_OFFER = [{"program": "X5", "card_link": "X5", "extra_cashback_percent": 5}]


def _card(card_id, bank, name, percent=1, categories=(), cap=None, links=()):
    return Card(card_id=card_id, bank=bank, name=name, tariff="t",
                cashback=CashbackTerms(base_percent=percent, selected_categories=list(categories), monthly_cap=cap),
                loyalty_links=list(links))


SUPER = Category(name="Супермаркеты", mcc=["5411"], percent=5)
ALFA_X5 = _card("alfa_1", "Альфа-Банк", "Альфа-Карта", links=["X5"])
ALFA_CAT = _card("alfa_2", "Альфа-Банк", "Альфа-Карта №2", categories=[SUPER])
TBANK = _card("tbank_1", "Т-Банк", "Дебетовая T-Банка")
CARDS = [ALFA_X5, ALFA_CAT, TBANK]


def test_card_rows_rank_by_cashback_and_flag_other_banks():
    rows = card_rows(1000000, "5411", CARDS, AccruedState(), X5)  # покупка на 10 000 ₽ в магазине с бонусами X5
    assert [(r["name"], r["cashback"]["kop"]) for r in rows] == [("Альфа-Карта", 60000), ("Альфа-Карта №2", 50000), ("Дебетовая T-Банка", 10000)]
    assert rows[0]["percent"]["text"] == "6%"
    assert [p["label"] for p in rows[0]["parts"]] == ["базовый процент", "Лояльность X5"]
    assert "note" not in rows[0] and "трат не видно" in rows[2]["note"]
    assert rows[1]["cap_left"] is None  # у карты без лимита


def test_loyalty_bonus_needs_linked_card_and_store_offer():
    plain_store = card_rows(1000000, "5411", [ALFA_X5, ALFA_CAT], AccruedState(), {})
    assert [r["cashback"]["kop"] for r in plain_store] == [50000, 10000]  # без акции магазина X5 не действует
    unlinked = card_rows(1000000, "5411", [TBANK], AccruedState(), X5)
    assert unlinked[0]["cashback"]["kop"] == 10000  # магазин предлагает X5, но карта не привязана


def test_card_rows_respect_cap_already_used_this_month():
    capped = _card("alfa_2", "Альфа-Банк", "Альфа-Карта №2", categories=[SUPER], cap=500000)
    state = AccruedState(category={"alfa_2": 480000})  # от лимита 5 000 ₽ осталось 200 ₽
    (row,) = card_rows(1000000, "5411", [capped], state, {})
    part = row["parts"][0]
    assert part["amount"]["kop"] == 20000 and part["capped"] and part["would_be_without_cap"]["kop"] == 50000
    assert row["cap_left"]["kop"] == 0
    # другая карта при этом не пострадала
    assert card_rows(1000000, "5411", [capped.model_copy(update={"card_id": "alfa_3"})], state, {})[0]["cashback"]["kop"] == 50000


def test_best_card_saves_against_baseline():
    result = best_card(1000000, "5812", CARDS, AccruedState(), X5, baseline_card_id="tbank_1")
    assert result["best"]["name"] == "Альфа-Карта" and result["best"]["cashback"]["kop"] == 10000
    assert result["baseline"]["name"] == "Дебетовая T-Банка"
    assert result["saving_vs_baseline"]["kop"] == 0  # без категории кафе все карты дают 1%
    assert best_card(1000000, "5411", CARDS, AccruedState(), X5)["saving_vs_baseline"]["kop"] == 50000  # baseline — худшая


def _cart(store, total, delivery=0, **extra):
    cart = {"store": store, "display_name": store.title(), "items_total": total, "discounts_total": 0, "delivery_fee": delivery,
            "grand_total": total + delivery, "missing": [], "eta": "15–30 минут", "mcc": "5411", "promotions_applied": [],
            "bank_offers": []}
    cart.update(extra)
    return cart


def test_compare_baskets_ranks_by_price_with_cashback():
    # во всех магазинах действует X5: карта с привязкой даёт 6% с итога
    result = compare_baskets(
        [_cart("lavka", 140000, bank_offers=X5_OFFER), _cart("perekrestok", 104500, 19900, bank_offers=X5_OFFER),
         _cart("samokat", 130000, bank_offers=X5_OFFER)],
        [ALFA_X5], AccruedState(), X5,
    )
    assert [r["store"] for r in result["ranking"]] == ["perekrestok", "samokat", "lavka"]
    best = result["best"]
    assert best["total"]["kop"] == 124400 and best["items"]["kop"] == 104500 and best["delivery"]["kop"] == 19900
    assert best["best_card"]["name"] == "Альфа-Карта" and best["best_card"]["cashback"]["kop"] == 7464
    assert best["effective_total"]["kop"] == 124400 - 7464
    assert result["most_expensive"]["store"] == "lavka" and result["most_expensive"]["total"]["kop"] == 140000
    assert result["saving_vs_most_expensive"]["kop"] == 15600
    assert result["saving_with_cashback"]["kop"] == (140000 - 8400) - (124400 - 7464)
    assert result["not_available"] == []


def test_compare_baskets_keeps_incomplete_and_too_small_carts_out_of_ranking():
    carts = [
        _cart("perekrestok", 104500, 19900),
        _cart("lavka", 60000, 9900, missing=[{"base_key": "bread_white", "name": "Хлеб белый нарезной 400 г"}]),
        _cart("samokat", 20000, 14900, shortfall=10000),
    ]
    result = compare_baskets(carts, [ALFA_X5], AccruedState(), X5)
    assert [r["store"] for r in result["ranking"]] == ["perekrestok"]
    assert sorted(r["store"] for r in result["not_available"]) == ["lavka", "samokat"]
    assert result["not_available"][0]["missing"][0]["base_key"] == "bread_white"
    assert next(r for r in result["not_available"] if r["store"] == "samokat")["shortfall"]["kop"] == 10000
    assert result["saving_vs_most_expensive"]["kop"] == 0


def test_compare_baskets_without_complete_carts_has_no_best():
    result = compare_baskets([_cart("lavka", 60000, missing=[{"base_key": "x"}])], [ALFA_X5], AccruedState(), X5)
    assert "best" not in result and result["ranking"] == [] and len(result["not_available"]) == 1


def test_compare_baskets_picks_best_card_per_store():
    # у Перекрёстка карта с X5 даёт 6%, в Самокате X5 не действует — там выгоднее карта с категорией 5%
    result = compare_baskets(
        [_cart("perekrestok", 124400, bank_offers=X5_OFFER), _cart("samokat", 124400)], CARDS, AccruedState(), X5,
    )
    by_store = {r["store"]: r for r in result["ranking"]}
    assert by_store["perekrestok"]["best_card"]["name"] == "Альфа-Карта"
    assert by_store["samokat"]["best_card"]["name"] == "Альфа-Карта №2"
