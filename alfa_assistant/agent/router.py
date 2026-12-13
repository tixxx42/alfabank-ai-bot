"""Резервный маршрутизатор по ключевым словам: когда модель недоступна или не вызвала ни одного инструмента.

Понимает типовые формулировки — этого хватает, чтобы ответить по шаблону на основные вопросы.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from ..formatting import rub_to_kop
from ..generator.reference import MERCHANT_ALIASES
from ..stores.catalog import _TOKEN, stem
from .tools import BASKET_SETS, BASIC_PRODUCT, find_category, find_merchant


@dataclass(frozen=True)
class Route:
    tool: str
    arguments: dict


_AMOUNT = re.compile(r"(\d[\d\s\u00a0\u202f]*?)(?:[.,](\d{1,2}))?\s*(?:₽|руб)")
# Сумма без знака валюты: «снять 50 000 наличными», «за 60000». Разряды могут быть отбиты любым неразрывным пробелом.
_PLAIN_NUMBER = re.compile(r"\b(\d{1,3}(?:[ \u00a0\u202f]\d{3})+|\d{4,})\b")
_VERBS = {
    "хот", "хочу", "куп", "купить", "купи", "заказ", "заказать", "найд", "найти", "сравн", "сравнить", "собер", "собери",
    "выгодн", "выгоднее", "подешевл", "дешевл", "дешевле", "корзин", "корзину", "могу", "мочь", "стоит", "взять", "возьм",
    "сегодн", "доставк", "доставкой", "недел", "могу", "лучше", "всего", "поиск", "где", "как", "какой", "какая", "какие",
    "подскаж", "подскажи", "посовет", "посоветуй", "посчита", "провер", "проверь", "скажи", "сколько", "каком", "каком",
}
_TAG_TO_PRODUCT = BASIC_PRODUCT  # что кладём в корзину, если в запросе упомянуто это слово

BREAKFAST = BASKET_SETS["завтрак"]


def _stems(text: str) -> list[str]:
    return [stem(token) for token in _TOKEN.findall(text.lower().replace("ё", "е"))]


def amount_in(text: str) -> int | None:
    """Сумма в копейках из текста: «за 60 000 ₽», «30000 рублей», «снять 50 000 наличными». None, если суммы нет."""
    found = _AMOUNT.findall(text.lower())
    if found:
        return rub_to_kop(_digits(found[-1][0]) + "." + (found[-1][1] or "0"))
    plain = _PLAIN_NUMBER.findall(text)
    return rub_to_kop(_digits(plain[0])) if plain else None


def _digits(text: str) -> str:
    """Число без разделителей разрядов: «30 000» → «30000» (пробел, неразрывный и узкий неразрывный)."""
    return text.replace(" ", "").replace("\u00a0", "").replace("\u202f", "")


def products_in(text: str) -> list[str]:
    """base_key товаров, которые упомянуты в запросе словами («молоко, хлеб, яйца и колу»)."""
    words = set(_stems(text))
    return [key for tag, key in _TAG_TO_PRODUCT.items() if tag in words]


def content_words(text: str) -> list[str]:
    """Значимые слова запроса — для поиска, когда конкретные товары не распознаны."""
    return [token for token in _TOKEN.findall(text.lower()) if len(token) >= 4 and stem(token) not in _VERBS][:4]


def route(text: str) -> list[Route]:
    """Какие инструменты вызвать по тексту запроса. Пусто — вопрос вне темы."""
    low = text.lower()
    amount = amount_in(text)
    merchant = find_merchant(text)
    category = find_category(text)
    card_args = {"amount_rub": amount / 100 if amount else None, "merchant": MERCHANT_ALIASES[merchant.key][0] if merchant else None,
                 "category": category if not merchant else None}

    if re.search(r"комисси|перев[ео]|снят|снять|наличн|банкомат", low):
        if re.search(r"сбп", low):
            operation = "sbp_transfer"
        elif re.search(r"номеру карты|по карточк|номеру карточк", low):
            operation = "card_transfer"
        elif re.search(r"наличн|снят|снять|банкомат", low):
            # «в чужом банкомате», «в банкомате другого банка»; «снять другу» — не про чужой банкомат
            other_bank = re.search(r"чуж|сторонн|не альфа|не сво[ей]|друг(ого|ой)\s+банк|ин(ого|ом)\s+банк", low)
            operation = "cash_other_atm" if other_bank else "cash"
        else:
            operation = "transfer"
        return [Route("check_fee", {"amount_rub": (amount or rub_to_kop(5000)) / 100, "operation": operation})]

    if re.search(r"какой картой|чем плат|чем оплат|какой карт", low) or re.search(r"покупаю|куплю|оплачу|оплачиваю", low):
        return [Route("which_card", card_args)]
    if re.search(r"категори", low):
        return [Route("recommend_cashback_categories", {})]
    if re.search(r"кэшбэк|кэшбек|бонус|балл", low) and re.search(r"накоп|начисл|сколько|когда|остал|сгор", low) and not (merchant or category):
        return [Route("cashback_summary", {})]
    if re.search(r"кэшбэк|кэшбек|бонус|балл", low) and (merchant or category):
        return [Route("which_card", card_args)]

    if re.search(r"корзин|купить|заказать|выгодн|дешевле|найди|найти|где|сравни", low):
        if re.search(r"завтрак", low):
            return [Route("compare_basket_prices", {"items": BREAKFAST})]
        items = products_in(text)
        if items:
            return [Route("compare_basket_prices", {"items": items})]
        queries = content_words(text)
        if queries:
            return [Route("search_products", {"queries": queries})]
    return []
