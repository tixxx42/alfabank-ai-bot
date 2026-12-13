"""Каталоги магазинов: общий базовый список товаров, у каждого магазина свои цены, наличие, акции и доставка.

base_key связывает один и тот же товар в разных магазинах — так корзины сравниваются «молоко с молоком».
"""

from __future__ import annotations

import json
import random
from datetime import date, timedelta

from .. import config

# (base_key, название, группа, базовая цена в копейках, теги для поиска)
BASE_PRODUCTS: tuple[tuple[str, str, str, int, tuple[str, ...]], ...] = (
    ("milk_32_1l", "Молоко 3,2% 1 л", "Молочные продукты", 9790, ("молоко",)),
    ("milk_25_1l", "Молоко 2,5% 1 л", "Молочные продукты", 9490, ("молоко",)),
    ("milk_09_1l", "Молоко 0,9% 1 л", "Молочные продукты", 8990, ("молоко",)),
    ("milk_free_1l", "Молоко безлактозное 1 л", "Молочные продукты", 12990, ("молоко",)),
    ("kefir_1l", "Кефир 1% 1 л", "Молочные продукты", 9490, ("кефир",)),
    ("yogurt_300", "Йогурт греческий 2,5% 300 г", "Молочные продукты", 8990, ("йогурт",)),
    ("tvorog_200", "Творог 5% 200 г", "Молочные продукты", 11990, ("творог",)),
    ("smetana_300", "Сметана 20% 300 г", "Молочные продукты", 13990, ("сметана",)),
    ("butter_180", "Масло сливочное 82% 180 г", "Молочные продукты", 16990, ("масло", "сливочное")),
    ("bread_white", "Хлеб белый нарезной 400 г", "Хлеб и выпечка", 5990, ("хлеб", "белый")),
    ("bread_black", "Хлеб «Бородинский» 400 г", "Хлеб и выпечка", 6990, ("хлеб", "бородинский", "черный")),
    ("bread_glutenfree", "Хлеб безглютеновый 300 г", "Хлеб и выпечка", 18990, ("хлеб", "безглютеновый")),
    ("baton", "Батон нарезной 350 г", "Хлеб и выпечка", 5490, ("батон", "хлеб")),
    ("croissant", "Круассан 75 г", "Хлеб и выпечка", 6990, ("круассан",)),
    ("eggs_c10", "Яйца куриные С0, 10 шт.", "Яйца", 14990, ("яйца",)),
    ("eggs_c6", "Яйца куриные С1, 6 шт.", "Яйца", 8990, ("яйца",)),
    ("cola_05", "Кола классическая 0,5 л", "Напитки", 10990, ("кола",)),
    ("cola_zero_05", "Кола без сахара 0,5 л", "Напитки", 11990, ("кола",)),
    ("lemonade_1l", "Лимонад 1 л", "Напитки", 9990, ("лимонад", "газировка")),
    ("juice_orange_1l", "Сок апельсиновый 1 л", "Напитки", 15990, ("сок",)),
    ("water_15", "Вода питьевая 1,5 л", "Напитки", 5990, ("вода",)),
    ("kvass_1l", "Квас 1 л", "Напитки", 11990, ("квас",)),
    ("chips_140", "Чипсы картофельные 140 г", "Снеки", 12990, ("чипсы",)),
    ("peanuts_100", "Арахис солёный 100 г", "Снеки", 7990, ("арахис",)),
    ("nuts_mix_200", "Орехи микс 200 г", "Снеки", 24990, ("орехи",)),
    ("chocolate_90", "Шоколад молочный 90 г", "Снеки", 9990, ("шоколад",)),
    ("cookies_300", "Печенье овсяное 300 г", "Снеки", 8990, ("печенье",)),
    ("cheese_rossiyskiy", "Сыр «Российский» 300 г", "Сыр и колбасы", 44990, ("сыр",)),
    ("cheese_mozzarella", "Сыр моцарелла 250 г", "Сыр и колбасы", 49990, ("сыр", "моцарелла")),
    ("sausage_400", "Колбаса докторская 400 г", "Сыр и колбасы", 47990, ("колбаса",)),
    ("ham_200", "Ветчина 200 г", "Сыр и колбасы", 34990, ("ветчина",)),
    ("chicken_fil_1kg", "Куриное филе 1 кг", "Мясо и рыба", 49990, ("курица", "филе")),
    ("pork_neck_1kg", "Свинина шейка 1 кг", "Мясо и рыба", 74990, ("свинина", "мясо")),
    ("beef_patty_400", "Котлеты из говядины 400 г", "Мясо и рыба", 44990, ("котлеты",)),
    ("salmon_1kg", "Горбуша с/м 1 кг", "Мясо и рыба", 59990, ("рыба", "горбуша")),
    ("banana_1kg", "Бананы, упаковка ~1 кг", "Овощи и фрукты", 13990, ("бананы", "банан")),
    ("apple_1kg", "Яблоки Гала, упаковка ~1 кг", "Овощи и фрукты", 15990, ("яблоки",)),
    ("tomato_500", "Помидоры 500 г", "Овощи и фрукты", 15990, ("помидоры",)),
    ("cucumber_500", "Огурцы 500 г", "Овощи и фрукты", 13990, ("огурцы", "огурец")),
    ("potato_1kg", "Картофель 1 кг", "Овощи и фрукты", 6990, ("картофель", "картошка")),
    ("onion_1kg", "Лук репчатый 1 кг", "Овощи и фрукты", 5990, ("лук",)),
    ("avocado_1pc", "Авокадо 1 шт.", "Овощи и фрукты", 12990, ("авокадо",)),
    ("salad_mix_200", "Салат листовой 200 г", "Овощи и фрукты", 13990, ("салат",)),
    ("oatmeal_400", "Хлопья овсяные 400 г", "Крупы и макароны", 9990, ("овсянка", "хлопья", "геркулес")),
    ("buckwheat_900", "Гречка 900 г", "Крупы и макароны", 12990, ("гречка",)),
    ("rice_900", "Рис 900 г", "Крупы и макароны", 11990, ("рис",)),
    ("pasta_450", "Макароны спиральки 450 г", "Крупы и макароны", 10990, ("макароны",)),
    ("muesli_400", "Мюсли с ягодами 400 г", "Крупы и макароны", 16990, ("мюсли",)),
    ("granola_300", "Гранола с орехами и мёдом 300 г", "Крупы и макароны", 21990, ("гранола",)),
    ("cereal_balls_375", "Шарики шоколадные 375 г", "Крупы и макароны", 16990, ("сухой завтрак", "шарики", "хлопья")),
    ("honey_250", "Мёд цветочный 250 г", "Завтрак", 27990, ("мёд", "мед")),
    ("jam_330", "Варенье клубничное 330 г", "Завтрак", 21990, ("варенье", "джем")),
    ("peanut_butter_250", "Паста арахисовая 250 г", "Завтрак", 27990, ("паста", "арахисовая")),
    ("icecream_1l", "Мороженое пломбир 1 л", "Заморозка", 22990, ("мороженое",)),
    ("pelmeni_450", "Пельмени 450 г", "Заморозка", 32990, ("пельмени",)),
    ("veg_mix_400", "Овощная смесь 400 г", "Заморозка", 13990, ("овощи", "заморозка")),
    ("ketchup_350", "Кетчуп 350 г", "Бакалея", 13990, ("кетчуп",)),
    ("mayo_400", "Майонез 400 г", "Бакалея", 13990, ("майонез",)),
    ("sunflower_oil_1l", "Масло подсолнечное 1 л", "Бакалея", 15990, ("масло", "подсолнечное")),
    ("sugar_1kg", "Сахар 1 кг", "Бакалея", 9990, ("сахар",)),
    ("salt_1kg", "Соль 1 кг", "Бакалея", 3490, ("соль",)),
    ("coffee_95", "Кофе растворимый 95 г", "Бакалея", 34990, ("кофе",)),
    ("tea_100", "Чай чёрный, 100 пакетиков", "Бакалея", 27990, ("чай",)),
    ("paper_towels_2", "Бумажные полотенца, 2 рулона", "Дом", 19990, ("полотенца",)),
)

# Характер магазинов из ТЗ: у каждого свой плюс, чтобы в разных корзинах выигрывали разные магазины.
STORES: dict[str, dict] = {
    "perekrestok": {
        "display_name": "Перекрёсток", "prefix": "pr", "mcc": "5411",
        "price_factor": 0.92,  # ниже цены
        "delivery": {"fee": 19900, "free_from": 150000, "min_order": 50000, "eta_minutes": 90, "next_slot": "сегодня 18:00\u202f–\u202f19:00"},
        "bank_offers": [{"program": "X5", "card_link": "X5", "extra_cashback_percent": 5}],  # бонусы X5
        "promo_types": ("discount_abs", "discount_pct"), "promo_count": (6, 10),
        # акции из примера ТЗ: скидка на молоко и «2 по цене 1» на колу
        "fixed_promos": (
            {"base_key": "milk_32_1l", "type": "discount_abs", "value": 2000, "valid": (-1, 12)},
            {"base_key": "cola_05", "type": "n_for_m", "n": 2, "m": 1, "valid": None},
        ),
    },
    "lavka": {
        "display_name": "Лавка", "prefix": "lv", "mcc": "5411",
        "price_factor": 1.14,  # быстро, но цены выше
        "delivery": {"fee": 9900, "free_from": 100000, "min_order": None, "eta_minutes": 20, "next_slot": "15\u202f–\u202f30 минут"},
        "bank_offers": [],
        "promo_types": ("discount_pct", "discount_abs"), "promo_count": (5, 8),
        "fixed_promos": (),
    },
    "samokat": {
        "display_name": "Самокат", "prefix": "sk", "mcc": "5411",
        "price_factor": 0.99,
        "delivery": {"fee": 14900, "free_from": 80000, "min_order": 30000, "eta_minutes": 25, "next_slot": "15\u202f–\u202f30 минут"},
        "bank_offers": [],
        "promo_types": ("n_for_m", "n_for_m", "discount_abs"), "promo_count": (8, 10),  # много акций «2 по цене 1»
        "fixed_promos": (),
    },
}
STORE_NAMES = tuple(STORES)
# Название магазина в предложном падеже — для фраз «в Перекрёстке»: названия партнёров пишутся без кавычек
STORE_PREPOSITIONAL = {"perekrestok": "Перекрёстке", "lavka": "Лавке", "samokat": "Самокате"}

# Базовые товары есть во всех магазинах и всегда в наличии — так типичную корзину можно собрать где угодно
# и сравнение магазинов получается содержательным. Магазины различаются «хвостом» ассортимента.
NON_CORE: frozenset[str] = frozenset({
    "milk_free_1l", "bread_glutenfree", "croissant", "lemonade_1l", "kvass_1l", "nuts_mix_200", "ham_200",
    "beef_patty_400", "salmon_1kg", "avocado_1pc", "granola_300", "cereal_balls_375", "peanut_butter_250",
    "veg_mix_400", "paper_towels_2", "cheese_mozzarella",
})
# Этот товар не возит ни один магазин — сценарий «товара нет нигде».
NEVER_CARRIED: frozenset[str] = frozenset({"salmon_1kg"})


def _price(rng: random.Random, base_k: int, factor: float) -> int:
    # Как на ценниках — 89,90 вместо 90,00; разброс ±4% вокруг множителя магазина.
    return max(int(base_k * factor * rng.uniform(0.96, 1.04)) // 10 * 10 - 10, 10)


def _promo(rng: random.Random, promo_id: str, product: dict, kind: str, as_of: date, status: str) -> dict:
    promo = {"id": promo_id, "product_ids": [product["id"]], "type": kind}
    if kind == "discount_abs":
        promo["value"] = max(int(product["price"] * rng.choice((0.1, 0.15, 0.2, 0.25, 0.3))) // 10 * 10, 10)
    elif kind == "discount_pct":
        promo["value"] = rng.choice((10, 15, 20, 25, 30))
    else:
        promo.update(n=rng.choice((2, 3)), m=1)

    window = {
        "active": (-rng.randint(3, 20), rng.randint(2, 10)),
        "expired": (-20, -rng.randint(1, 5)),  # акция уже закончилась — в корзине не применяется
        "upcoming": (rng.randint(1, 5), rng.randint(6, 15)),  # ещё не началась
    }[status]
    promo["valid_from"] = (as_of + timedelta(days=window[0])).isoformat()
    promo["valid_to"] = (as_of + timedelta(days=window[1])).isoformat()
    return promo


def generate_store(store: str, as_of: date, rng: random.Random) -> dict:
    cfg = STORES[store]
    order = {p[0]: i for i, p in enumerate(BASE_PRODUCTS)}
    # Магазин берёт 86–97% базового списка: все базовые товары плюс часть «хвоста».
    core = [p for p in BASE_PRODUCTS if p[0] not in NON_CORE]
    tail = [p for p in BASE_PRODUCTS if p[0] in NON_CORE and p[0] not in NEVER_CARRIED]
    extra = round(len(BASE_PRODUCTS) * rng.randint(86, 97) / 100) - len(core)
    carried = core + rng.sample(tail, max(extra, 0))
    products = [
        {
            "id": f"{cfg['prefix']}_{p[0]}", "name": p[1], "category": p[2], "base_key": p[0],
            "price": _price(rng, p[3], cfg["price_factor"]), "unit": "шт", "in_stock": True, "tags": list(p[4]),
        }
        for p in sorted(carried, key=lambda p: order[p[0]])
    ]
    # 3–5% товаров «нет в наличии» — из «хвоста», чтобы базовая корзина была доступна везде.
    pool = [p for p in products if p["base_key"] in NON_CORE]
    for product in rng.sample(pool, min(max(1, round(len(products) * rng.uniform(0.03, 0.05))), len(pool))):
        product["in_stock"] = False

    promotions = []
    by_key = {p["base_key"]: p for p in products}
    for i, fixed in enumerate(cfg["fixed_promos"]):
        promo = {"id": f"{cfg['prefix']}{i + 1}", "product_ids": [by_key[fixed["base_key"]]["id"]], "type": fixed["type"]}
        promo.update({k: v for k, v in fixed.items() if k in ("value", "n", "m")})
        if fixed["valid"]:
            promo["valid_from"] = (as_of + timedelta(days=fixed["valid"][0])).isoformat()
            promo["valid_to"] = (as_of + timedelta(days=fixed["valid"][1])).isoformat()
        promotions.append(promo)

    in_stock = [p for p in products if p["in_stock"]]
    for i, product in enumerate(rng.sample(in_stock, min(rng.randint(*cfg["promo_count"]), len(in_stock)))):
        # Всего 5–10 акций; среди них одна уже закончилась, одна ещё не началась.
        status = ("expired", "upcoming")[i] if i < 2 else "active"
        promotions.append(_promo(rng, f"{cfg['prefix']}{len(cfg['fixed_promos']) + i + 1}", product, rng.choice(cfg["promo_types"]), as_of, status))

    return {
        "store": store,
        "display_name": cfg["display_name"],
        "as_of": as_of.isoformat(),
        "mcc": cfg["mcc"],
        "products": products,
        "promotions": promotions,
        "delivery": cfg["delivery"],
        "bank_offers": cfg["bank_offers"],
    }


def generate_stores(as_of: date | None = None, seed: int | None = None) -> dict[str, dict]:
    as_of, seed = as_of or config.demo_date(), seed or config.SEED
    return {store: generate_store(store, as_of, random.Random(f"{seed}:store:{store}")) for store in STORE_NAMES}


def load_or_generate_stores() -> dict[str, dict]:
    """Каталоги всех магазинов: из data/generated/stores, а если их нет или дата другая — генерируем и сохраняем."""
    as_of = config.demo_date().isoformat()
    catalogs: dict[str, dict] = {}
    for store in STORE_NAMES:
        path = config.STORES_DIR / f"{store}.json"
        if path.exists():
            catalog = json.loads(path.read_text(encoding="utf-8"))
            if catalog.get("as_of") == as_of:
                catalogs[store] = catalog
    if len(catalogs) == len(STORE_NAMES):
        return catalogs
    catalogs = generate_stores()
    config.STORES_DIR.mkdir(parents=True, exist_ok=True)
    for store, catalog in catalogs.items():
        (config.STORES_DIR / f"{store}.json").write_text(json.dumps(catalog, ensure_ascii=False, indent=1), encoding="utf-8")
    return catalogs


__all__ = ["BASE_PRODUCTS", "STORES", "STORE_NAMES", "generate_store", "generate_stores", "load_or_generate_stores"]
