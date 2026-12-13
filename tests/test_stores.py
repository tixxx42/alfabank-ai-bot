from datetime import date

import pytest

from alfa_assistant.domain import load_loyalty_programs
from alfa_assistant.engine import AccruedState, compare_baskets
from alfa_assistant.formatting import apply_percent
from alfa_assistant.generator.catalogs import NEVER_CARRIED, NON_CORE
from alfa_assistant.profiles import load_profile
from alfa_assistant.stores import catalog as cat
from alfa_assistant.stores.client import StoreHub, StoreError

K = 100  # рубли → копейки


def _product(pid, base_key, name, price, tags=(), in_stock=True):
    return {"id": pid, "base_key": base_key, "name": name, "category": "Тест", "price": price, "unit": "шт", "in_stock": in_stock, "tags": list(tags)}


CATALOG = {
    "store": "test", "display_name": "Тест", "as_of": "2026-12-02", "mcc": "5411",
    "products": [
        _product("t_milk", "milk_32_1l", "Молоко 3,2% 1 л", 8990, ["молоко"]),
        _product("t_cola", "cola_05", "Кола классическая 0,5 л", 10990, ["кола"]),
        _product("t_bread", "bread_white", "Хлеб белый нарезной 400 г", 5990, ["хлеб"], in_stock=False),
        _product("t_eggs", "eggs_c10", "Яйца куриные С0, 10 шт.", 14990, ["яйца"]),
    ],
    "promotions": [
        {"id": "p1", "product_ids": ["t_milk"], "type": "discount_abs", "value": 2000, "valid_from": "2026-12-01", "valid_to": "2026-12-14"},
        {"id": "p2", "product_ids": ["t_cola"], "type": "n_for_m", "n": 2, "m": 1},  # без сроков — действует всегда
        {"id": "p3", "product_ids": ["t_eggs"], "type": "discount_pct", "value": 10, "valid_from": "2026-11-01", "valid_to": "2026-11-30"},  # истекла
        {"id": "p4", "product_ids": ["t_eggs"], "type": "discount_pct", "value": 20, "valid_from": "2026-12-05", "valid_to": "2026-12-20"},  # ещё не началась
    ],
    "delivery": {"fee": 19900, "free_from": 150000, "min_order": 50000, "eta_minutes": 90, "next_slot": "сегодня 18:00–19:00"},
    "bank_offers": [{"program": "X5", "card_link": "X5", "extra_cashback_percent": 5}],
}


def test_build_cart_matches_tz_example_line():
    cart = cat.build_cart(CATALOG, [{"product_id": "t_milk", "qty": 2}])
    assert cart["items"] == [{"product_id": "t_milk", "base_key": "milk_32_1l", "name": "Молоко 3,2% 1 л", "qty": 2, "price": 8990, "discount": 4000, "total": 13980}]
    assert cart["promotions_applied"] == ["Молоко 3,2% 1 л: скидка −40\u202f₽"]
    assert cart["delivery_fee"] == 19900 and cart["eta"] == "сегодня 18:00–19:00" and cart["bank_offers"] == CATALOG["bank_offers"]


def test_build_cart_promos_missing_and_min_order():
    cart = cat.build_cart(CATALOG, [
        {"product_id": "t_milk", "qty": 2}, {"product_id": "t_cola", "qty": 3},
        {"product_id": "t_bread", "qty": 1}, {"product_id": "nope", "qty": 1}, {"product_id": "t_eggs", "qty": 0},
    ])
    cola = cart["items"][1]
    assert cola["discount"] == 10990 and cola["total"] == 21980  # «2 по цене 1»: за 3 штуки платим за 2
    assert [m["name"] for m in cart["missing"]] == ["Хлеб белый нарезной 400 г", None, "Яйца куриные С0, 10 шт."]
    assert cart["promotions_applied"][1] == "Кола классическая 0,5 л: 2 по цене 1"
    assert (cart["items_total"], cart["discounts_total"]) == (17980 + 32970, 4000 + 10990)
    assert cart["grand_total"] == 17980 + 32970 - 14990 + 19900
    assert cart["shortfall"] == 50000 - (17980 + 32970 - 14990)  # ниже минимального заказа 500 ₽
    assert cart["store"] == "test" and cart["display_name"] == "Тест" and cart["mcc"] == "5411"


def test_build_cart_free_delivery_and_promo_dates():
    free = cat.build_cart(CATALOG, [{"product_id": "t_eggs", "qty": 11}])  # 1 648,90 ₽ — выше порога бесплатной доставки
    assert free["delivery_fee"] == 0 and free["grand_total"] == 11 * 14990 and free["shortfall"] == 0
    assert free["promotions_applied"] == []  # на дату снимка ни одна акция на яйца не действует
    assert cat.build_cart(CATALOG, [{"product_id": "t_eggs", "qty": 1}], day=date(2026, 11, 15))["items"][0]["discount"] == 1499
    assert cat.build_cart(CATALOG, [{"product_id": "t_eggs", "qty": 1}], day=date(2026, 12, 10))["items"][0]["discount"] == 2998
    assert cat.active_promotions(CATALOG, date(2026, 12, 25)) == [CATALOG["promotions"][1]]


def test_build_cart_with_nothing_available_costs_nothing():
    cart = cat.build_cart(CATALOG, [{"product_id": "t_bread", "qty": 1}, {"product_id": "nope", "qty": 2}])
    assert cart["items"] == [] and cart["grand_total"] == 0 and cart["delivery_fee"] == 0
    assert cart["shortfall"] == 50000 and len(cart["missing"]) == 2


def test_promo_discount_never_exceeds_price():
    assert cat.promo_discount({"type": "discount_abs", "value": 999999}, 100, 2) == 200
    assert cat.promo_discount({"type": "n_for_m", "n": 3, "m": 2}, 100, 7) == 400  # 2 набора по 3 штуки, в каждом 2 бесплатные
    assert cat.promo_discount({"type": "unknown"}, 100, 1) == 0


def test_search_handles_endings_and_unknown_goods():
    names = lambda query: [p["name"] for p in cat.search_products(CATALOG, query)]
    assert names("молоко") == names("молока") == ["Молоко 3,2% 1 л"]
    assert names("колу") == ["Кола классическая 0,5 л"]
    assert names("Яйца куриные") == ["Яйца куриные С0, 10 шт."]
    bread = cat.search_products(CATALOG, "хлеб")[0]
    assert bread["in_stock"] is False  # найдётся, но в корзину не попадёт
    assert cat.search_products(CATALOG, "икра") == [] and cat.search_products(CATALOG, "") == []
    assert "promotion" in cat.search_products(CATALOG, "молоко")[0]


def test_delivery_options():
    assert cat.delivery_options(CATALOG) == CATALOG["delivery"]


# --- сгенерированные каталоги ---

STORES = ("perekrestok", "lavka", "samokat")
BIG = ["milk_32_1l", "bread_white", "eggs_c10", "cola_05", "chicken_fil_1kg", "cheese_rossiyskiy", "potato_1kg",
       "coffee_95", "tea_100", "sugar_1kg", "sunflower_oil_1l", "onion_1kg"]


def _compare(catalogs, keys, qty=1):
    profile = load_profile("multibank")
    carts = [
        cat.build_cart(catalogs[s], [{"product_id": next((p["id"] for p in catalogs[s]["products"] if p["base_key"] == k), None), "qty": qty} for k in keys])
        for s in STORES
    ]
    return compare_baskets(carts, profile.cards, AccruedState(), load_loyalty_programs(), "alfa_1")


def test_staples_are_everywhere_and_tail_varies(catalogs):
    for store, catalog in catalogs.items():
        keys = {p["base_key"]: p for p in catalog["products"]}
        assert all(keys[k]["in_stock"] for k in keys if k not in NON_CORE), "базовые товары всегда в наличии"
        assert not any(keys[k]["in_stock"] is False and k not in NON_CORE for k in keys), "нет в наличии — только хвост"
        assert not (NEVER_CARRIED & set(keys))
    carried = [{p["base_key"] for p in c["products"]} for c in catalogs.values()]
    assert all(not (NON_CORE - c) == () for c in carried)  # хвост у каждого свой
    assert set.intersection(*carried) >= {"milk_32_1l", "bread_white", "eggs_c10", "cola_05"}


def test_different_stores_win_on_different_baskets(catalogs):
    """Маленькая корзина — «Лавка», средняя — «Самокат», большая — «Перекрёсток» (условия доставки из ТЗ)."""
    small = _compare(catalogs, ["milk_32_1l", "bread_white"])
    medium = _compare(catalogs, BIG[:7])
    large = _compare(catalogs, BIG)
    assert small["best"]["store"] == "lavka" and medium["best"]["store"] == "samokat" and large["best"]["store"] == "perekrestok"
    assert len(small["not_available"]) == 2  # «Перекрёсток» и «Самокат» не дотягивают до минимального заказа
    assert all(r["shortfall"] for r in small["not_available"])
    assert large["saving_vs_most_expensive"]["kop"] > 0 and len(large["ranking"]) == 3
    assert large["best"]["delivery_free"] and medium["best"]["eta"] == "15\u202f–\u202f30 минут"


def test_tz_basket_is_complete_in_every_store(catalogs):
    result = _compare(catalogs, ["milk_32_1l", "bread_white", "eggs_c10", "cola_05"])
    assert {r["store"] for r in result["ranking"] + result["not_available"]} == set(STORES)
    assert result["best"]["store"] == "samokat"
    perekrestok = next(r for r in result["ranking"] + result["not_available"] if r["store"] == "perekrestok")
    assert perekrestok["discounts"]["kop"] == 2000  # акция на молоко из примера ТЗ


def test_nowhere_to_be_found_product(catalogs):
    result = _compare(catalogs, ["salmon_1kg"])
    assert "best" not in result and len(result["not_available"]) == 3
    for catalog in catalogs.values():
        assert cat.search_products(catalog, "горбуша") == []


def test_same_cashback_percent_in_every_store(catalogs):
    """У мультибанкера карта не привязана к X5 — процент кэшбэка во всех магазинах одинаковый, суммы разные."""
    result = _compare(catalogs, BIG)
    by_store = {r["store"]: r for r in result["ranking"]}
    assert {r["best_card"]["percent"]["text"] for r in result["ranking"]} == {"5%"}
    for row in result["ranking"]:
        assert row["best_card"]["cashback"]["kop"] == apply_percent(row["total"]["kop"], 5)


# --- MCP-серверы по настоящему протоколу (подключение hub — общая фикстура в conftest) ---

def test_mcp_servers_answer_over_stdio(hub, catalogs):
    for store in STORES:
        found = hub.call(store, "search_products", {"query": "молоко"})
        assert found and all({"id", "base_key", "name", "price", "in_stock"} <= set(p) for p in found)
        promos = hub.call(store, "get_promotions")
        assert 1 <= len(promos) <= 10 and all({"id", "type", "product_ids"} <= set(p) for p in promos)
        options = hub.call(store, "get_delivery_options")
        assert options == catalogs[store]["delivery"]
        items = [{"product_id": catalogs[store]["products"][0]["id"], "qty": 2}]
        assert hub.call(store, "build_cart", {"items": items}) == cat.build_cart(catalogs[store], items)
    all_found = hub.search("хлеб")
    assert set(all_found) == set(STORES)


def test_hub_reports_broken_server():
    broken = StoreHub(modules={"ghost": "alfa_assistant.stores.does_not_exist"})
    with pytest.raises(StoreError):
        broken.call("ghost", "get_promotions")
    with pytest.raises(StoreError):
        StoreHub().call("unknown-store", "get_promotions")
