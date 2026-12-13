"""Сравнение корзин магазинов: с учётом цен, акций, доставки и кэшбэка по картам."""

from __future__ import annotations

from ..domain import Card, LoyaltyProgram
from ..formatting import view
from .best_card import ROW_FIELDS, card_rows
from .cashback import AccruedState


def compare_baskets(
    carts: list[dict],
    cards: list[Card],
    state: AccruedState,
    programs: dict[str, LoyaltyProgram],
    baseline_card_id: str | None = None,
) -> dict:
    """carts — ответы build_cart магазинов. Ранжирует только полные корзины, которые можно заказать."""
    rows = []
    for cart in carts:
        # бонусы программ лояльности (например, X5) дают только магазины из bank_offers корзины
        offered = {offer["program"] for offer in cart.get("bank_offers", [])}
        active = {code: program for code, program in programs.items() if code in offered}
        ranking = card_rows(cart["grand_total"], cart.get("mcc"), cards, state, active)
        best = ranking[0]
        rows.append({
            "store": cart["store"],
            "name": cart.get("display_name") or cart["store"],
            "total": view(cart["grand_total"]),
            "items": view(cart["items_total"] - cart["discounts_total"]),
            "discounts": view(cart["discounts_total"]),
            "delivery": view(cart["delivery_fee"]),
            "delivery_free": cart["delivery_fee"] == 0,
            "eta": cart.get("eta", ""),
            "missing": cart.get("missing", []),
            "shortfall": view(cart["shortfall"]) if cart.get("shortfall") else None,
            "empty": not cart.get("items", [1]),  # корзина, в которой не нашлось ни одного товара
            "promos": cart.get("promotions_applied", []),
            "best_card": {key: best.get(key) for key in ROW_FIELDS if key in best},
            "effective_total": view(cart["grand_total"] - best["cashback"]["kop"]),
        })
    orderable = [r for r in rows if not r["missing"] and r["shortfall"] is None and not r["empty"]]
    ranked = sorted(orderable, key=lambda r: r["effective_total"]["kop"])
    result = {"ranking": ranked, "not_available": [r for r in rows if r not in orderable]}
    if ranked:
        best = ranked[0]
        priciest = max(ranked, key=lambda r: r["total"]["kop"])
        result["best"] = best
        result["most_expensive"] = {"store": priciest["store"], "name": priciest["name"], "total": priciest["total"]}
        result["saving_vs_most_expensive"] = view(priciest["total"]["kop"] - best["total"]["kop"])
        result["saving_with_cashback"] = view(priciest["effective_total"]["kop"] - best["effective_total"]["kop"])
    return result
