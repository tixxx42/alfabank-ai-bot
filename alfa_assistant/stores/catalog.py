"""Логика магазина поверх каталога: поиск, акции, доставка и сборка корзины. Все суммы в копейках."""

from __future__ import annotations

import re
from datetime import date

from ..formatting import apply_percent, fmt_pct, fmt_rub
from ..generator.catalogs import load_or_generate_stores

_TOKEN = re.compile(r"[a-zа-яё0-9]+")
_STOPWORDS = {"и", "в", "на", "с", "по", "за", "для", "или", "шт", "кг", "литр"}
# Грубая нормализация русских окончаний: «молока» и «молоко» → «молок», «огурцы» и «огурец» → «огур».
_SUFFIXES = (
    "ами", "ями", "ах", "ях", "ов", "ев", "ей", "ой", "ый", "ий", "ая", "яя", "ое", "ее", "ом", "ем", "ам", "ям", "ми",
    "ую", "юю", "цы", "ец", "у", "ю", "а", "я", "ы", "и", "е", "о",
)


def _tokens(text: str) -> list[str]:
    return _TOKEN.findall(text.lower().replace("ё", "е"))


def stem(word: str) -> str:
    for suffix in _SUFFIXES:
        if len(word) - len(suffix) >= 3 and word.endswith(suffix):
            return word[: -len(suffix)]
    return word


def _product_tokens(product: dict) -> set[str]:
    return {stem(t) for t in _tokens(product["name"]) + [t for tag in product["tags"] for t in _tokens(tag)]}


def _token_score(query: str, candidate: str) -> int:
    """3 — основы совпали, 2 — совпало начало, 1 — одна основа внутри другой. Короткие основы — только точное совпадение:
    иначе «г» от «350 г» находится внутри любого слова на «г», а «кол» — внутри «молок»."""
    if query == candidate:
        return 3
    if len(query) >= 4 and len(candidate) >= 4:
        if query.startswith(candidate) or candidate.startswith(query):
            return 2
        if query in candidate or candidate in query:
            return 1
    return 0


def search_products(catalog: dict, query: str, limit: int = 6) -> list[dict]:
    """Товары по запросу: каждый значимый токен запроса должен найтись в названии или тегах товара."""
    wanted = [stem(t) for t in _tokens(query) if len(t) >= 2 and t not in _STOPWORDS]
    promos = {pid: promo for promo in active_promotions(catalog) for pid in promo["product_ids"]}
    found = []
    for product in catalog["products"]:
        tokens = _product_tokens(product)
        scores = [max((_token_score(w, t) for t in tokens), default=0) for w in wanted]
        if not wanted or not all(scores):
            continue
        promo = promos.get(product["id"])
        found.append((sum(scores), product["price"], product, promo))
    found.sort(key=lambda hit: (-hit[0], hit[1]))
    return [
        {
            "id": product["id"], "base_key": product["base_key"], "name": product["name"], "category": product["category"],
            "price": product["price"], "unit": product["unit"], "in_stock": product["in_stock"],
            "promotion": promo_text(promo, product["name"], product["price"], 1) if promo else None,
        }
        for _, _, product, promo in found[:limit]
    ]


def active_promotions(catalog: dict, day: date | None = None) -> list[dict]:
    """Акции, действующие на дату демо-снимка. Акция без сроков действует всегда."""
    today = (day or date.fromisoformat(catalog["as_of"])).isoformat()
    return [
        promo for promo in catalog["promotions"]
        if promo.get("valid_from", today) <= today <= promo.get("valid_to", today)
    ]


def promo_discount(promo: dict, price_k: int, qty: int) -> int:
    if promo["type"] == "discount_abs":
        return min(promo["value"], price_k) * qty
    if promo["type"] == "discount_pct":
        return apply_percent(price_k, promo["value"]) * qty
    if promo["type"] == "n_for_m":  # «2 по цене 1»: за каждые n штук m штуки бесплатные
        return qty // promo["n"] * promo["m"] * price_k
    return 0


def promo_text(promo: dict, name: str, price_k: int, qty: int = 1) -> str:
    if promo["type"] == "discount_abs":
        return f"{name}: скидка −{fmt_rub(promo_discount(promo, price_k, qty))}"
    if promo["type"] == "discount_pct":
        return f"{name}: скидка {fmt_pct(promo['value'])}"
    if promo["type"] == "n_for_m":
        return f"{name}: {promo['n']} по цене {promo['n'] - promo['m']}"
    return name


def delivery_options(catalog: dict) -> dict:
    return dict(catalog["delivery"])


def build_cart(catalog: dict, items: list[dict], day: date | None = None) -> dict:
    """Корзина с ценами, скидками и доставкой. Товара нет в наличии или он неизвестен — попадает в missing."""
    promos = active_promotions(catalog, day)
    by_id = {product["id"]: product for product in catalog["products"]}
    lines, missing, applied = [], [], []
    items_total = discounts_total = 0
    for item in items:
        product = by_id.get(item.get("product_id"))
        qty = int(item.get("qty") or 0)
        if product is None or not product["in_stock"] or qty <= 0:
            known = product or {}
            missing.append({"product_id": item.get("product_id"), "base_key": known.get("base_key"), "name": known.get("name")})
            continue
        discount = 0
        for promo in promos:
            if product["id"] in promo["product_ids"]:
                got = promo_discount(promo, product["price"], qty)
                if got:
                    discount += got
                    applied.append(promo_text(promo, product["name"], product["price"], qty))
        discount = min(discount, product["price"] * qty)
        items_total += product["price"] * qty
        discounts_total += discount
        lines.append({
            "product_id": product["id"], "base_key": product["base_key"], "name": product["name"], "qty": qty,
            "price": product["price"], "discount": discount, "total": product["price"] * qty - discount,
        })

    subtotal = items_total - discounts_total
    delivery = catalog["delivery"]
    delivery_fee = 0 if not lines or subtotal >= delivery["free_from"] else delivery["fee"]
    min_order = delivery.get("min_order")
    return {
        "store": catalog["store"],
        "display_name": catalog["display_name"],
        "mcc": catalog["mcc"],
        "items": lines,
        "items_total": items_total,
        "discounts_total": discounts_total,
        "delivery_fee": delivery_fee,
        "grand_total": subtotal + delivery_fee,
        "missing": missing,
        "eta": delivery["next_slot"],
        "bank_offers": catalog["bank_offers"],
        "min_order": min_order,
        "shortfall": max(min_order - subtotal, 0) if min_order else 0,
        "promotions_applied": applied,
    }


def load_catalog(store: str) -> dict:
    return load_or_generate_stores()[store]
