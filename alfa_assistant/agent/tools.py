"""Инструменты агента: обёртка над движком, моком банка и MCP-магазинами.

Результат инструмента — словарь с готовыми строками (суммы, проценты, даты). Модель переносит их в ответ,
а проверка чисел сверяет каждое число ответа с этими же результатами. LLM ничего не считает.
"""

from __future__ import annotations

import inspect
from dataclasses import dataclass
from datetime import date

from ..dates import fmt_month, fmt_period, month_shift
from ..domain import ALFA_BANK, GROUP_OF, BonusAccountDetail, Operation, UserProfile, load_loyalty_programs, load_tariffs
from ..engine import AccruedState, best_card, card_rows, check_fee, compare_baskets, recommend, replay
from ..engine.fees import LIMITS
from ..engine.summary import summarize
from ..formatting import pct_view, rub_to_kop, view
from ..generator.catalogs import BASE_PRODUCTS, STORE_NAMES
from ..generator.reference import CASHBACK_MENU, MERCHANTS, MERCHANT_ALIASES
from ..profiles import load_profile
from ..stores import catalog as store_catalog
from ..stores.catalog import _TOKEN, stem
from ..stores.client import StoreError, StoreHub
from .bank import BankClient, BankError

# Подсказки по словам из запроса, если магазин не назван прямо.
CATEGORY_HINTS = {
    "Электроника и техника": ("телевизор", "телефон", "ноутбук", "планшет", "техник", "электроник", "наушник", "компьютер", "гаджет", "смартфон"),
    "Кафе и рестораны": ("кафе", "ресторан", "кофейн", "столов", "пиццери", "бургер", "обед", "завтрак в"),
    "Такси": ("такси",),
    "Транспорт": ("метро", "автобус", "транспорт"),
    "Аптеки": ("аптек", "лекарств"),
    "АЗС": ("азс", "заправк", "бензин"),
    "Одежда и аксессуары": ("одежд", "куртк", "плать", "обув", "кроссовк", "джинс"),
    "Путешествия": ("путешеств", "отель", "авиабилет", "самолёт", "перелёт", "билет на поезд"),
    "Развлечения": ("кино", "развлеч", "театр", "концерт"),
    "Красота и здоровье": ("красот", "салон", "фитнес", "спортзал", "массаж"),
    "Дом и ремонт": ("ремонт", "мебел", "строительн", "для дома", "инструмент"),
    "Супермаркеты": ("супермаркет", "продукт", "бакале"),
    "Телефон, интернет, ТВ": ("интернет", "связь", "мобильн", "телевиден", "подписк"),
}

# Первый товар с таким тегом — то, что имеет в виду пользователь, назвав товар без уточнений («молоко», «хлеб»).
# Его берёт маршрутизатор и первым предлагает поиск, чтобы модель не собирала корзину из дешёвых вариантов
BASIC_PRODUCT: dict[str, str] = {}
_PRODUCT_NAME: dict[str, str] = {}
for _key, _name, _group, _price, _tags in BASE_PRODUCTS:
    _PRODUCT_NAME[_key] = _name
    for _tag in _tags:
        BASIC_PRODUCT.setdefault(stem(_tag), _key)

# Набор по слову из запроса: «завтрак» — это базовые товары из списка. Поиск отдаёт их по этому слову,
# а маршрутизатор собирает из них корзину — состав набора один и тот же
BASKET_SETS: dict[str, list[str]] = {"завтрак": ["eggs_c10", "milk_32_1l", "bread_white", "oatmeal_400", "butter_180", "banana_1kg"]}


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    parameters: dict


_CATEGORY_HINT = " Название категории: одно из «" + "», «".join(CASHBACK_MENU) + "»."
_AMOUNT = {"type": "number", "description": "Сумма в рублях."}

TOOLS: list[Tool] = [
    Tool(
        "search_products",
        "Найти товары во всех магазинах (Перекрёсток, Лавка, Самокат). В queries передай отдельные слова: [\"молоко\", \"хлеб\"]. "
        "Возвращает подходящие товары с base_key, названием, ценой и акцией. Возьми кандидата с basic: true и передай его base_key "
        "в compare_basket_prices. Названный набор («завтрак») вернёт товары этого набора.",
        {"type": "object", "properties": {"queries": {"type": "array", "items": {"type": "string"}}}, "required": ["queries"]},
    ),
    Tool(
        "compare_basket_prices",
        "Собрать корзину из товаров (base_key из search_products, можно с qty) во всех магазинах и сравнить: "
        "цены, акции, доставку и кэшбэк по картам. Возвращает рейтинг магазинов, лучшую карту и выгоду.",
        {
            "type": "object",
            "properties": {
                "items": {
                    "type": "array",
                    "description": "Товары корзины: base_key (или объект {base_key, qty}).",
                    "items": {"anyOf": [{"type": "string"}, {"type": "object", "properties": {"base_key": {"type": "string"}, "qty": {"type": "integer"}}}]},
                }
            },
            "required": ["items"],
        },
    ),
    Tool(
        "which_card",
        "Какой картой платить за покупку: сравнивает все карты клиента по кэшбэку с учётом категорий и лимитов. "
        "Передай сумму; назови merchant (магазин: «Пятёрочка», «М.Видео») или category, если магазин не назван."
        + _CATEGORY_HINT,
        {
            "type": "object",
            "properties": {
                "amount_rub": {"type": "number", "description": "Сумма покупки в рублях. Если сумма неизвестна — не передавай: тогда сравню проценты."},
                "merchant": {"type": "string", "description": "Магазин или сеть."},
                "category": {"type": "string", "description": "Категория покупки, если магазин не назван."},
            },
        },
    ),
    Tool(
        "recommend_cashback_categories",
        "Подобрать категории кэшбэка на следующий месяц по истории трат за три месяца: что выбрать, сколько это даст в рублях "
        "и сколько вы выиграете против текущего выбора.",
        {"type": "object", "properties": {}},
    ),
    Tool(
        "cashback_summary",
        "Сколько кэшбэка накоплено на бонусных счетах, сколько ждёт выплаты и когда начислят.",
        {"type": "object", "properties": {}},
    ),
    Tool(
        "check_fee",
        "Проверить комиссию за перевод или снятие наличных: по тарифам карты и остатку бесплатного лимита в этом месяце. "
        "Возвращает варианты без комиссии.",
        {
            "type": "object",
            "properties": {
                "amount_rub": _AMOUNT,
                "operation": {
                    "type": "string",
                    "enum": ["transfer", "cash", "sbp_transfer", "card_transfer", "cash_own_atm", "cash_other_atm"],
                    "description": "transfer — любой перевод в другой банк, cash — снятие наличных; или конкретный способ.",
                },
            },
            "required": ["amount_rub", "operation"],
        },
    ),
]
TOOL_NAMES = tuple(tool.name for tool in TOOLS)


@dataclass
class PersonaContext:
    """Всё, что нужно инструментам: профиль карт, тарифы и операции персоны на дату демо-снимка."""

    persona_id: str
    as_of: date
    profile: UserProfile
    tariffs: dict
    programs: dict
    operations: list[Operation]

    @property
    def current_month(self) -> str:
        return self.as_of.strftime("%Y-%m")

    @property
    def full_months(self) -> list[str]:
        return [month_shift(self.current_month, -i) for i in (3, 2, 1)]

    @property
    def alfa_cards(self) -> dict:
        return {c.card_id: c for c in self.profile.alfa_cards}

    @property
    def baseline(self) -> str | None:
        return next(iter(self.alfa_cards), None)

    def state(self) -> AccruedState:
        """Сколько кэшбэка уже начислено в текущем месяце — лимиты карт учитывают это."""
        return replay(self.operations, self.alfa_cards, self.programs, self.current_month)


def _norm(text: str) -> str:
    return " ".join(text.lower().replace("ё", "е").replace("«", " ").replace("»", " ").split())


def _stems(text: str) -> list[str]:
    return [stem(token) for token in _TOKEN.findall(_norm(text))]


def find_merchant(text: str | None):
    """Мерчант по названию в любом падеже («в Пятёрочку», «в Лавке»). При нескольких совпадениях — самое длинное."""
    if not text:
        return None
    words = _stems(text)
    best: tuple[tuple, str] | None = None
    for key, aliases in MERCHANT_ALIASES.items():
        for alias in aliases:
            alias_stems = _stems(alias)
            hit = alias_stems and any(
                words[i: i + len(alias_stems)] == alias_stems for i in range(len(words) - len(alias_stems) + 1)
            )
            if hit:
                score = (len(alias_stems), sum(map(len, alias_stems)))
                if best is None or score > best[0]:
                    best = (score, key)
    return MERCHANTS[best[1]] if best else None


def find_category(*texts: str | None) -> str | None:
    for text in texts:
        if not text:
            continue
        haystack = _norm(text)
        for name in CASHBACK_MENU:
            if _norm(name) in haystack:
                return name
        for name, hints in CATEGORY_HINTS.items():
            if any(hint in haystack for hint in hints):
                return name
    return None


def _rub_to_kop(value) -> int | None:
    if value is None or value == "":
        return None
    kopecks = rub_to_kop(float(value))
    if kopecks < 0:
        raise ValueError("сумма не может быть отрицательной")
    return kopecks


_BASE_NAMES = {product[0]: product[1] for product in BASE_PRODUCTS}


class ToolKit:
    """Исполняет инструменты агента. Контекст персоны подгружается при первом вызове."""

    def __init__(self, bank: BankClient, hub: StoreHub | None = None):
        self.bank = bank
        self.hub = hub
        self._context: PersonaContext | None = None

    @property
    def context(self) -> PersonaContext:
        if self._context is None:
            as_of = date.fromisoformat(self.bank.personas()["as_of"])
            self._context = PersonaContext(
                persona_id=self.bank.persona_id,
                as_of=as_of,
                profile=load_profile(self.bank.persona_id),
                tariffs=load_tariffs(),
                programs=load_loyalty_programs(),
                operations=[Operation.model_validate(op) for op in self.bank.operations()],
            )
        return self._context

    def execute(self, name: str, arguments: dict | None) -> dict:
        if name not in TOOL_NAMES:
            return {"error": f"Неизвестный инструмент {name}"}
        method = getattr(self, f"_{name}")
        accepted = inspect.signature(method).parameters
        arguments = arguments if isinstance(arguments, dict) else {}
        try:
            return method(**{key: value for key, value in arguments.items() if key in accepted})
        except (BankError, StoreError) as exc:
            return {"error": str(exc)}
        except (TypeError, ValueError, KeyError) as exc:
            return {"error": f"Неверные аргументы инструмента {name}: {exc}"}
        except Exception as exc:  # непредвиденный сбой (банк, MCP-сервер) — сообщаем модели, а не роняем диалог
            return {"error": f"Сбой инструмента {name}: {type(exc).__name__}: {exc}"}

    # --- корзина ---

    def _search_products(self, queries: list[str]) -> dict:
        if self.hub is None:
            return {"error": "Магазины не подключены"}
        names = {store: store_catalog.load_catalog(store)["display_name"] for store in STORE_NAMES}
        output = []
        for query in queries if isinstance(queries, list) else [queries]:
            words = [stem(word) for word in _TOKEN.findall(str(query).lower().replace("ё", "е"))]
            keys = next((BASKET_SETS[word] for word in words if word in BASKET_SETS), None)
            if keys:  # назван набор, а не товар: отдаём его товары — искать в магазинах само слово «завтрак» бессмысленно
                found = self._search_products([_PRODUCT_NAME[key] for key in keys])
                if "error" in found:
                    return found
                by_key = {candidate["base_key"]: candidate for entry in found["queries"] for candidate in entry["candidates"]}
                output.append({"query": str(query), "set": keys, "candidates": [{**by_key[key], "basic": True} for key in keys if key in by_key]})
                continue
            merged: dict[str, dict] = {}
            for store in STORE_NAMES:
                try:
                    found = self.hub.call(store, "search_products", {"query": str(query)})
                except StoreError as exc:
                    return {"error": str(exc)}
                for product in found:
                    entry = merged.setdefault(
                        product["base_key"],
                        {"base_key": product["base_key"], "name": product["name"], "stores": [], "prices": [], "promotion": None},
                    )
                    entry["promotion"] = entry["promotion"] or product.get("promotion")
                    if product["in_stock"]:
                        entry["stores"].append(names[store])
                        entry["prices"].append(product["price"])
            basic = BASIC_PRODUCT.get(stem(str(query)))
            available = [entry for entry in merged.values() if entry["stores"]]
            candidates = sorted(available, key=lambda entry: (entry["base_key"] != basic, -len(entry["stores"]), min(entry["prices"])))[:5]
            offered = []
            for entry in candidates:
                candidate = {
                    "base_key": entry["base_key"], "name": entry["name"], "in_stores": len(entry["stores"]), "stores": entry["stores"],
                    "price_min": view(min(entry["prices"])), "price_max": view(max(entry["prices"])), "promotion": entry["promotion"],
                }
                if entry["base_key"] == basic:
                    candidate["basic"] = True
                offered.append(candidate)
            output.append({"query": str(query), "candidates": offered})
        return {"stores_checked": len(STORE_NAMES), "queries": output}

    def _resolve_item(self, raw, catalogs: dict) -> tuple[dict | None, str]:
        """Товар корзины по base_key; если это свободный текст — лучший результат поиска. None, если товара нет."""
        if isinstance(raw, dict):
            base_key, qty, source = raw.get("base_key"), int(raw.get("qty") or 1), raw.get("base_key")
        else:
            base_key, qty, source = raw, 1, raw
        text = str(base_key or "").strip()
        known = {p["base_key"]: p for catalog in catalogs.values() for p in catalog["products"]}
        resolved_key = text if text in known else ""
        if not resolved_key and text and self.hub is not None:
            found = self._search_products([text])["queries"][0]["candidates"]
            resolved_key = found[0]["base_key"] if found else ""
        if not resolved_key or qty <= 0:
            return None, _BASE_NAMES.get(text, str(source))  # для пользователя — название товара, а не ключ
        return {"base_key": resolved_key, "name": known[resolved_key]["name"], "qty": qty, "requested": source}, str(source)

    def _compare_basket_prices(self, items: list) -> dict:
        if self.hub is None:
            return {"error": "Магазины не подключены"}
        ctx = self.context
        catalogs = {store: store_catalog.load_catalog(store) for store in STORE_NAMES}
        resolved, unknown = [], []
        for raw in items if isinstance(items, list) else [items]:
            item, text = self._resolve_item(raw, catalogs)
            (resolved if item else unknown).append(item or text)
        if not resolved:  # ни один товар не нашёлся — сравнивать нечего
            return {"items": [], "unknown_items": unknown, "ranking": [], "not_available": [], "found_nowhere": unknown}
        carts, unavailable = [], []
        for store, catalog in catalogs.items():
            by_key = {p["base_key"]: p["id"] for p in catalog["products"]}
            lines = [{"product_id": by_key.get(item["base_key"]), "qty": item["qty"]} for item in resolved]
            try:
                carts.append(self.hub.call(store, "build_cart", {"items": lines}))
            except StoreError:
                unavailable.append(catalog["display_name"])
        result = compare_baskets(carts, ctx.profile.cards, ctx.state(), ctx.programs, ctx.baseline)
        result.update(items=resolved, unknown_items=unknown, stores_unavailable=unavailable)
        return result

    # --- карта ---

    def _which_card(self, amount_rub=None, merchant: str | None = None, category: str | None = None) -> dict:
        ctx = self.context
        amount_k = _rub_to_kop(amount_rub)
        found = find_merchant(merchant) or find_merchant(category)
        if found:
            mcc, where, category_name = found.mcc, MERCHANT_ALIASES[found.key][0], None
            programs = {code: ctx.programs[code] for code in found.loyalty if code in ctx.programs}
        else:
            category_name = find_category(category, merchant)
            mcc, where, programs = (CASHBACK_MENU[category_name][0] if category_name else None), None, {}
        purchase = {"amount": view(amount_k) if amount_k is not None else None, "merchant": where, "mcc": mcc, "category": category_name}

        if amount_k is None:  # сумма неизвестна — сравниваем проценты, а не рубли
            rows = card_rows(0, mcc, ctx.profile.cards, ctx.state(), programs)
            rows.sort(key=lambda row: (-(row["percent"] or {"percent": 0})["percent"], row["name"]))
            for row in rows:  # рублей в ответе нет: с нулевой суммой это «0 ₽», и модель выдаёт их за результат
                row["cashback"] = None
                for part in row.get("parts", []):
                    part["amount"] = None
                    part["would_be_without_cap"] = None
            return {"purchase": purchase, "best": rows[0], "ranking": rows, "percent_only": True}
        result = best_card(amount_k, mcc, ctx.profile.cards, ctx.state(), programs, ctx.baseline)
        result["purchase"] = purchase
        return result

    # --- категории и сводка ---

    def _recommend_cashback_categories(self) -> dict:
        ctx = self.context
        cards = [result for card in ctx.profile.alfa_cards if (result := recommend(ctx.operations, card, ctx.full_months))]
        return {"next_month": fmt_month(month_shift(ctx.current_month, 1)), "period": fmt_period(ctx.full_months), "cards": cards}

    def _cashback_summary(self) -> dict:
        details = [BonusAccountDetail.model_validate(self.bank.bonus_account(a["accountNumber"])) for a in self.bank.bonus_accounts()]
        return summarize(details)

    # --- комиссии ---

    def _check_fee(self, amount_rub, operation: str = "transfer") -> dict:
        """Комиссия для конкретного способа — вместе с альтернативами той же группы (переводы или наличные)."""
        ctx = self.context
        asked = operation if operation in LIMITS else None
        group = GROUP_OF[asked] if asked else operation
        kinds = [kind for kind in LIMITS if GROUP_OF[kind] == group]
        if not kinds:
            raise ValueError(f"Неизвестная операция «{operation}»")
        amount_k = _rub_to_kop(amount_rub)
        if amount_k is None:
            raise ValueError("нужна сумма операции")
        usage = {}
        for card in ctx.profile.alfa_cards:
            payload = self.bank.limits(card.card_id)
            for kind, (group_name, key, _) in LIMITS.items():
                usage[(card.card_id, kind)] = payload["month"][group_name]["limits"][key]["turnover"]["value"]
        result = check_fee(amount_k, kinds, ctx.profile.cards, ctx.tariffs, usage)
        worst = max(option["fee"]["kop"] for option in result["options"])
        result.update(asked=asked, saving_vs_worst=view(worst - result["best"]["fee"]["kop"]))
        return result
