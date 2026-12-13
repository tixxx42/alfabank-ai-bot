"""Ответы по шаблону: запасной вариант, когда модель ошиблась в числах или недоступна.

Шаблоны печатают только те числа, что уже есть в результатах инструментов, — проверку чисел проходят всегда.
"""

from __future__ import annotations

from ..domain import ALFA_BANK
from ..generator.catalogs import STORE_NAMES, STORE_PREPOSITIONAL

OUT_OF_SCOPE = (
    "Я помогаю с покупками и платежами: сравню корзину в магазинах и подскажу, какой картой платить, "
    "подберу категории кэшбэка, посчитаю кэшбэк и проверю комиссию. Спросите об этом."
)
FAILURE = "Не получилось посчитать точно. Попробуйте переформулировать — например: «где выгоднее купить молоко и хлеб»."


def _fee(option: dict) -> str:
    return option["fee"]["rub"] if option["fee"]["kop"] else "без комиссии"


def _lower_first(text: str) -> str:
    return text[0].lower() + text[1:] if text else text


def _upper_first(text: str) -> str:
    # не str.capitalize(): он делает строчными всё после первой буквы и ломает «СБП»
    return text[0].upper() + text[1:] if text else text


def _card(card: dict) -> str:
    """«картой Альфа‑Карта» — названия продуктов банк пишет без кавычек; чужой карте добавляем банк."""
    return f"картой {card['name']}" + ("" if card["bank"] == ALFA_BANK else f" ({card['bank']})")


def _in_store(store_id: str, name: str | None = None) -> str:
    """«в Перекрёстке» — название партнёра банк пишет без кавычек, поэтому нужно согласовать падеж."""
    return f"в {STORE_PREPOSITIONAL.get(store_id, f'«{name or store_id}»')}"


def _percent_breakdown(parts: list[dict]) -> str:
    if len(parts) > 1:
        return " (" + " + ".join(f"{p['percent']['text']} — {_lower_first(p['label'])}" for p in parts) + ")"
    if parts and parts[0]["label"] != "базовый процент":
        return f" — категория «{parts[0]['label']}»"
    return ""


def baskets(result: dict) -> str:
    best = result.get("best")
    rows = [row for row in result.get("not_available", []) if not row.get("empty")]
    if not best:
        if not rows:  # ни в одном магазине не нашлось ни одного товара
            names = ", ".join(str(item) for item in result.get("unknown_items", [])) or "Этого товара"
            stores = ", ни ".join(_in_store(store) for store in STORE_NAMES)
            return f"К сожалению, {_lower_first(names)} нет ни в одном магазине — ни {stores}."
        lines = ["Полную корзину сейчас не собрать ни в одном магазине:"]
        for row in rows:
            problems = []
            if row["missing"]:
                problems.append("нет: " + ", ".join(m["name"] or m["base_key"] or "нужного товара" for m in row["missing"]))
            if row["shortfall"]:
                problems.append(f"до минимального заказа не хватает {row['shortfall']['rub']}")
            lines.append(f"— в магазине «{row['name']}» " + ", ".join(problems) + ".")
        return "\n".join(lines)

    delivery = "доставка бесплатно" if best["delivery_free"] else f"доставка {best['delivery']['rub']}"
    detail = f"товары {best['items']['rub']} + {delivery}"
    if best["discounts"]["kop"]:
        detail += f", скидки −{best['discounts']['rub']}"
    lines = [f"Дешевле всего — {best['name']} с доставкой: {best['total']['rub']} ({detail})."]

    card = best["best_card"]
    if card["cashback"]["kop"]:
        percent = f" ({card['percent']['text']})" if card.get("percent") else ""
        lines.append(f"Платите {_card(card)}: вернётся {card['cashback']['rub']}{percent}.")
    else:
        lines.append("Кэшбэка по вашим картам за эту покупку нет.")

    if len(result["ranking"]) > 1 and result["saving_vs_most_expensive"]["kop"] > 0:
        top = result["most_expensive"]
        lines.append(
            f"Выгода против самого дорогого варианта ({top['name']}, {top['total']['rub']}) — {result['saving_vs_most_expensive']['rub']}."
        )
    for row in rows:
        if row["missing"]:
            names = ", ".join(m["name"] or m["base_key"] or "часть товаров" for m in row["missing"])
            lines.append(f"В магазине «{row['name']}» нет: {names}.")
        elif row["shortfall"]:
            items = "товары дешевле" if row["items"]["kop"] < best["items"]["kop"] else f"вышло бы {row['total']['rub']}"
            lines.append(f"В магазине «{row['name']}» {items}, но до минимального заказа не хватает {row['shortfall']['rub']}.")
    if result.get("unknown_items"):
        lines.append("Не нашёл: " + ", ".join(str(item) for item in result["unknown_items"]) + ".")
    return "\n".join(lines)


def which_card(result: dict) -> str:
    purchase, best = result["purchase"], result["best"]
    where = f" в магазине «{purchase['merchant']}»" if purchase.get("merchant") else (
        f" в категории «{purchase['category']}»" if purchase.get("category") else ""
    )
    if result.get("percent_only"):  # сумма не названа — только проценты
        return (
            f"В магазине «{purchase['merchant']}» выгоднее всего платить {_card(best)}: "
            f"вернётся {best['percent']['text']}{_percent_breakdown(best.get('parts', []))}. "
            "Назовите сумму покупки — посчитаю кэшбэк в рублях."
        )
    if not best["cashback"]["kop"]:
        return f"За покупку на {purchase['amount']['rub']}{where} кэшбэка по вашим картам не будет."
    lines = [
        f"За покупку на {purchase['amount']['rub']}{where} платите {_card(best)}: "
        f"вернётся {best['cashback']['rub']}" + (f" ({best['percent']['text']})" if best.get("percent") else "") + "."
    ]
    if len(best.get("parts", [])) > 1:
        lines.append("Это " + " + ".join(f"{p['amount']['rub']} — {_lower_first(p['label'])} ({p['percent']['text']})" for p in best["parts"]) + ".")
    if result["saving_vs_baseline"]["kop"] > 0:
        baseline = result["baseline"]
        lines.append(
            f"Обычной картой {baseline['name']} вернулось бы {baseline['cashback']['rub']} — разница {result['saving_vs_baseline']['rub']}."
        )
    if best.get("cap_left") and best["cap_left"]["kop"] == 0:
        lines.append("Эта покупка заберёт весь месячный лимит кэшбэка по карте — больше в этом месяце она не вернёт.")
    if best.get("note"):
        lines.append(best["note"])
    return "\n".join(lines)


def categories(result: dict) -> str:
    cards = result.get("cards") or []
    if not cards:
        return "По вашим картам Альфы категории кэшбэка не выбирают — у них фиксированный процент."
    lines = []
    for info in cards:
        card_name = info["card"]["name"]
        if not info["recommend"]:
            lines.append(f"По карте {card_name} за {result['period']} не было трат, под которые есть выгодные категории.")
            continue
        picks = ", ".join(f"«{r['category']}» ({r['percent']['text']}, ≈ {r['cashback_per_month']['rub']} в месяц)" for r in info["recommend"])
        line = f"По карте {card_name} на {result['next_month']} выберите {picks}."
        gain = info["gain_per_month"]["kop"]
        if gain > 0:
            line += (
                f" Это ≈ {info['total_per_month']['rub']} в месяц вместо {info['current_total_per_month']['rub']} сейчас — "
                f"плюс {info['gain_per_month']['rub']} в месяц ({info['gain_per_year']['rub']} за год)."
            )
        elif info["add"]:
            line += f" Сумма та же ({info['total_per_month']['rub']} в месяц), но этот набор лучше подходит под траты за {result['period']}."
        else:
            line += f" Текущий выбор уже лучший: ≈ {info['total_per_month']['rub']} в месяц."
        lines.append(line)
    return "\n".join(lines)


def summary(result: dict) -> str:
    lines = [f"Кэшбэка накоплено: {result['total_balance']['rub']}."]
    for account in result["accounts"]:  # перечень счетов — маркированный список, маркер банка — среднее тире
        text = f"– {account['program']}: на счёте {account['balance']['rub']}"
        if account["awaiting_payout"]["kop"]:
            text += f", ещё {account['awaiting_payout']['rub']} начислят {account['payout_date']}"
        if account["accrued_this_month"]["kop"]:
            text += f"; за текущий месяц уже накопилось {account['accrued_this_month']['rub']}, они придут {account['this_month_payout_date']}"
        lines.append(text + ".")
    return "\n".join(lines)


def fee(result: dict) -> str:
    options, best = result["options"], result["best"]
    alfa = [option for option in options if option["bank"] == ALFA_BANK] or options
    several_cards = len({option["card"] for option in alfa}) > 1
    asked = result.get("asked")

    def line(option: dict) -> str:
        label = f" картой «{option['card']}»" if several_cards else ""
        return f"{_upper_first(option['title'])}{label} — {_lower_first(option['why'])}."

    # сначала — про что спросили, потом альтернативы (способ без комиссии)
    if asked:
        lines = [line(option) for option in alfa if option["kind"] == asked]
        lines += [line(option) for option in alfa if option["kind"] != asked]
    else:
        lines = [line(option) for option in alfa]
    if result["saving_vs_worst"]["kop"] > 0 and len(alfa) > 1:
        lines.append(f"Дешевле всего — {_lower_first(best['title'])}: {_fee(best)}. Экономия {result['saving_vs_worst']['rub']}.")
    return "\n".join(lines)


def search(result: dict) -> str:
    lines = []
    for query in result.get("queries", []):
        found = query["candidates"]
        if not found:
            lines.append(f"«{query['query']}» не нашёл ни в одном магазине.")
            continue
        top = found[0]
        where = "во всех трёх магазинах" if len(top["stores"]) == 3 else "в магазинах " + ", ".join(top["stores"])
        lines.append(f"«{query['query']}»: например, {top['name']} — от {top['price_min']['rub']} до {top['price_max']['rub']} {where}.")
    lines.append("Скажите, что положить в корзину, — сравню магазины и подскажу, какой картой заплатить.")
    return "\n".join(lines)


RENDERERS = {
    "compare_basket_prices": baskets,
    "which_card": which_card,
    "recommend_cashback_categories": categories,
    "cashback_summary": summary,
    "check_fee": fee,
    "search_products": search,
}
