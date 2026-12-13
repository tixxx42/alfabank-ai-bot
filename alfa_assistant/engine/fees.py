"""Комиссии: по тарифам и остатку бесплатного лимита за месяц. Тарифов в API Альфы нет — берём их из tariffs.json."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass

from ..domain import ALFA_BANK, OP_KINDS, Card, Tariff, Operation
from ..formatting import amount, apply_percent, fmt_pct, fmt_rub, pct_view, view

UNLIMITED = 100000000  # так API показывает «без лимита»: 1 000 000 ₽ (как в примере ТЗ)

LIMITS = {
    "cash_own_atm": ("cashWithdrawals", "atmWithdrawals", "Снятие наличных в банкоматах РФ"),
    "cash_other_atm": ("cashWithdrawals", "otherAtmWithdrawals", "Снятие наличных в банкоматах других банков"),
    "sbp_transfer": ("transfers", "sbpToOtherBank", "Переводы в другие банки по СБП"),
    "card_transfer": ("transfers", "byCardNumber", "Переводы по номеру карты в другие банки"),
}


@dataclass(frozen=True)
class FeeResult:
    fee_k: int
    free_rest_k: int  # остаток бесплатного лимита до этой операции
    over_limit_k: int  # сколько не поместилось в лимит
    base_k: int  # база, от которой взят процент
    small_operation: bool = False  # комиссия из-за того, что операция меньше бесплатного минимума


def calc_fee(rule, amount_k: int, used_k: int) -> FeeResult:
    """Комиссия за операцию, если в этом месяце по такому же правилу уже прошло used_k."""
    free_rest = max(rule.free_per_month - used_k, 0)
    if rule.min_free_operation and 0 < amount_k < rule.min_free_operation:
        return FeeResult(rule.small_operation_fee, free_rest, 0, 0, True)
    over = max(amount_k - free_rest, 0)
    fee = rule.flat_fee
    base = 0
    if over > 0 and rule.fee_percent:
        base = over if rule.on_excess_only else amount_k
        fee = max(fee + apply_percent(base, rule.fee_percent), rule.fee_min)
        if rule.fee_max is not None:
            fee = min(fee, rule.fee_max)
    return FeeResult(fee, free_rest, over, base)


def month_usage(operations, month: str, card_id: str | None = None) -> dict[str, int]:
    """Сколько уже прошло в месяце по каждому виду операций с лимитом: вид → копейки."""
    usage: dict[str, int] = defaultdict(int)
    for op in operations:
        if op.month == month and op.direction == "EXPENSE" and op.kind in LIMITS and (card_id is None or op.card_id == card_id):
            usage[op.kind] += op.kop
    return dict(usage)


def _limit_entry(title: str, rule, used_k: int) -> dict:
    top = rule.free_per_month if rule.free_per_month > 0 else UNLIMITED
    return {
        "title": title,
        "max": amount(top),
        "rest": amount(max(top - used_k, 0)),
        "turnover": amount(used_k),
        "type": "GENERAL",
        "isPersonal": False,
    }


def limits_payload(tariff: Tariff, usage: dict[str, int]) -> dict:
    """Ответ /limits/general по тарифу карты и её использованным лимитам за месяц."""
    month: dict[str, dict] = {}
    for kind, (group, key, title) in LIMITS.items():
        month.setdefault(group, {"title": "Снятие наличных" if group == "cashWithdrawals" else "Переводы", "limits": {}})
        month[group]["limits"][key] = _limit_entry(title, tariff.rule(kind), usage.get(kind, 0))
    return {"oneTime": {}, "day": {}, "month": month}


def _why(rule, res: FeeResult, used_k: int) -> str:
    """Объяснение комиссии словами — с теми же числами, что и в остальных полях."""
    if res.fee_k == 0:
        if rule.free_per_month:
            return (
                f"Без комиссии: бесплатный лимит {fmt_rub(rule.free_per_month)} в месяц, "
                f"использовано {fmt_rub(used_k)}, остаток {fmt_rub(res.free_rest_k)}"
            )
        return "Без комиссии по тарифу"
    if res.small_operation:
        return (
            f"Операция меньше {fmt_rub(rule.min_free_operation)}, поэтому бесплатный лимит не действует: "
            f"комиссия {fmt_rub(res.fee_k)} (бесплатно от {fmt_rub(rule.min_free_operation)} за операцию)"
        )
    parts = []
    if rule.free_per_month:
        parts.append(f"бесплатный остаток {fmt_rub(res.free_rest_k)} меньше суммы")
    if rule.fee_percent:
        raw = apply_percent(res.base_k, rule.fee_percent)
        if res.fee_k > raw:
            parts.append(f"по проценту вышло бы {fmt_rub(raw)}, но минимум по тарифу — {fmt_rub(res.fee_k)}")
        elif res.fee_k < raw:
            parts.append(f"по проценту вышло бы {fmt_rub(raw)}, но максимум по тарифу — {fmt_rub(res.fee_k)}")
        else:
            parts.append(f"комиссия {fmt_pct(rule.fee_percent)} от {fmt_rub(res.base_k)} = {fmt_rub(res.fee_k)}")
    return parts[0][0].upper() + "; ".join(parts)[1:]


def _option(kind: str, title: str, card: Card, tariff: Tariff, used_k: int, amount_k: int, usage_known: bool) -> dict:
    rule = tariff.rule(kind)
    res = calc_fee(rule, amount_k, used_k)
    option = {
        "kind": kind,
        "title": title,
        "card": card.name,
        "bank": card.bank,
        "fee": view(res.fee_k),
        "has_fee": res.fee_k > 0,
        "free_limit_per_month": view(rule.free_per_month) if rule.free_per_month else None,
        "free_min_operation": view(rule.min_free_operation) if rule.min_free_operation else None,
        "used_this_month": view(used_k),
        "rest": view(res.free_rest_k),
        "percent": pct_view(rule.fee_percent) if rule.fee_percent else None,
        "why": _why(rule, res, used_k),
    }
    if not usage_known:
        option["note"] = "По карте другого банка остаток лимита не виден — считаем, что лимит не использован."
    return option


def check_fee(
    amount_k: int,
    kinds: list[str],
    cards: list[Card],
    tariffs: dict[str, Tariff],
    usage: dict[tuple[str, str], int],
) -> dict:
    """Варианты операции по каждой карте и способу: комиссия, остаток лимита и объяснение.

    usage — сколько уже прошло в этом месяце: (card_id, вид) → копейки. Для карт других банка остаток неизвестен.
    """
    options = []
    for card in cards:
        tariff = tariffs.get(card.tariff)
        if tariff is None:
            continue
        for kind in kinds:
            known = card.is_alfa
            used = usage.get((card.card_id, kind), 0) if known else 0
            options.append(_option(kind, OP_KINDS[kind], card, tariff, used, amount_k, known))
    options.sort(key=lambda o: (o["fee"]["kop"], o["bank"] != ALFA_BANK, o["card"], o["kind"]))
    return {
        "amount": view(amount_k),
        "options": options,
        "best": options[0] if options else None,
    }
