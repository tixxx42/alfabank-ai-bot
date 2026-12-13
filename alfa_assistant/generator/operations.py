"""Операции по персоне: доходы, покупки, переводы и снятия наличных.

Кэшбэк и комиссии считаются движком по тем же правилам, что действуют в ассистенте, — поэтому цифры
в выписке, на бонусных счетах и в подсказках согласованы между собой.
"""

from __future__ import annotations

import json
import random
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime

from .. import config
from ..dates import month_days, month_shift, payout_date
from ..domain import (
    BonusAccount, BonusTransaction, LoyaltyProgram, OpCategory, Operation, Party, Tariff, Terminal, UserProfile, amt,
    load_loyalty_programs, load_tariffs,
)
from ..engine.cashback import Accrual, AccruedState, accrue, loyalty_field
from ..engine.fees import calc_fee
from ..profiles import load_profile
from .personas import ATM_OTHER, ATM_OWN, FRIENDS, PERSONAS, PersonaSpec
from .reference import CATEGORY_AMOUNTS, MERCHANTS, OP_CATEGORIES

ALFA_BIK = "044525593"
ALFA_NAME = "Альфа Банк"
HISTORY_MONTHS = 3  # полных месяца истории до текущего

_KIND = {  # служебные виды операций → (type, title, comment, категория)
    "sbp_transfer": ("T01", "Перевод по СБП в другой банк", "Перевод по номеру телефона", "transfers"),
    "card_transfer": ("T01", "Перевод по номеру карты в другой банк", "Перевод в другой банк", "transfers"),
    "cash_own_atm": ("C01", "Снятие наличных", "Банкомат Альфа-Банка", "cash"),
    "cash_other_atm": ("C01", "Снятие наличных", "Банкомат другого банка", "cash"),
}
_ACCOUNT_OPENED = {"student": "2023-09-01", "couple": "2014-05-20", "pensioner": "2019-06-10", "multibank": "2016-11-02"}


@dataclass
class Plan:
    """Запланированная операция до расчёта кэшбэка и комиссии."""

    when: datetime
    kind: str
    amount_k: int
    card_id: str
    merchant: object | None = None
    title: str = ""
    party: Party | None = None  # контрагент: работодатель или получатель перевода


def _nice(rng: random.Random, lo: int, hi: int) -> int:
    k = rng.randint(lo, hi)
    return k // 100 * 100 if k >= 100000 else k  # крупные суммы — в целых рублях


def _time(rng: random.Random, day: date, hours: tuple[int, int]) -> datetime:
    minute = rng.randint(hours[0] * 60, hours[1] * 60 - 1)
    return datetime(day.year, day.month, day.day, minute // 60, minute % 60, rng.randint(0, 59), rng.randint(0, 99) * 10000)


def _date(month: str, day: int) -> date:
    return date(int(month[:4]), int(month[5:7]), day)


def _stamp(when: datetime) -> str:
    # Как в примере с портала: 2022-01-17T14:47:49.65Z
    return f"{when:%Y-%m-%dT%H:%M:%S}.{when.microsecond // 10000:02d}Z"


def history_window(today: date) -> tuple[list[str], str]:
    """Три полных месяца до текущего и текущий неполный месяц."""
    current = today.strftime("%Y-%m")
    return [month_shift(current, -i) for i in range(HISTORY_MONTHS, 0, -1)], current


def full_months(today: date) -> list[str]:
    return history_window(today)[0]


def _routine(spec: PersonaSpec, rng: random.Random, month: str, last_day: int, keep_prob: float) -> list[Plan]:
    plans = []
    for pat in spec.patterns:
        merchant = MERCHANTS[pat.merchant]
        for _ in range(rng.randint(*pat.per_month)):
            if keep_prob < 1 and rng.random() > keep_prob:
                continue
            lo, hi = pat.amount or merchant.amount or CATEGORY_AMOUNTS[merchant.cat]
            day = rng.randint(min(pat.days[0], last_day), min(pat.days[1], last_day))
            plans.append(Plan(_time(rng, _date(month, day), merchant.hours), "purchase", _nice(rng, lo, hi), spec.default_card, merchant))
    for inc in spec.incomes:
        days = [d for d in inc.days if d <= last_day]
        if not days:
            continue
        for day in rng.sample(days, min(rng.randint(*inc.per_month), len(days))):
            plans.append(Plan(
                _time(rng, _date(month, day), (9, 12)), "income", _nice(rng, *inc.amount), spec.default_card,
                title=inc.title, party=Party(name=inc.sender, bankName=inc.bank),
            ))
    return plans


def _plans(spec: PersonaSpec, rng: random.Random, today: date) -> list[Plan]:
    full, current = history_window(today)
    plans: list[Plan] = []
    for month in full:
        plans += _routine(spec, rng, month, month_days(month), 1.0)
    plans += _routine(spec, rng, current, today.day, today.day / month_days(current))

    for big in spec.big_purchases:
        merchant = MERCHANTS[big.merchant]
        for _ in range(rng.randint(*big.count)):
            month = rng.choice(full)
            plans.append(Plan(_time(rng, _date(month, rng.randint(1, month_days(month))), merchant.hours), "purchase", _nice(rng, *big.amount), spec.default_card, merchant))

    for event in spec.fee_events:
        for rel in event.months:
            month = month_shift(current, rel)
            last = today.day if month == current else month_days(month)
            span = last // len(event.amounts)
            for i, (lo, hi) in enumerate(event.amounts):
                # Несколько операций одного события идут по порядку: первая — в начале месяца, следующая — позже.
                low = i * span + 1
                day = max(1, min(rng.randint(low, max((i + 1) * span, low)), last))
                hours = (min(9 + 3 * i, 18), min(12 + 3 * i, 21))
                plans.append(Plan(_time(rng, _date(month, day), hours), event.kind, _nice(rng, lo, hi), spec.default_card))
    return sorted(plans, key=lambda p: p.when)


def _op_id(rng: random.Random, seen: set[str]) -> str:
    while True:
        op_id = f"{rng.randint(10**12, 10**13 - 1)}MOCOIBSR {rng.randint(0, 99999):05d}"
        if op_id not in seen:
            seen.add(op_id)
            return op_id


def _realize(
    spec: PersonaSpec,
    profile: UserProfile,
    plans: list[Plan],
    tariffs: dict[str, Tariff],
    programs: dict[str, LoyaltyProgram],
    rng: random.Random,
) -> tuple[list[Operation], dict[str, list[Accrual]]]:
    """Превращает план в операции по порядку времени, считая кэшбэк и комиссии движком.

    Возвращает операции и начисления кэшбэка по операциям: id операции → список начислений по программам.
    """
    cards = {c.card_id: c for c in profile.alfa_cards}
    ops: list[Operation] = []
    per_op: dict[str, list[Accrual]] = {}
    seen: set[str] = set()
    state = AccruedState()
    used: dict[tuple[str, str], int] = defaultdict(int)
    month: str | None = None
    for plan in plans:
        card = cards[plan.card_id]
        if plan.when.strftime("%Y-%m") != month:  # лимиты кэшбэка и бесплатные лимиты считаются за месяц
            state, used, month = AccruedState(), defaultdict(int), plan.when.strftime("%Y-%m")
        op_id = _op_id(rng, seen)

        direction, loyalty, fee = "EXPENSE", None, None
        terminal = recipient = comment = mcc = category = None
        typ, title, cashout, other_client = "A01", "", False, False
        sender = Party(
            name=spec.full_name, accountNumber=card.account_number or "", bankBik=ALFA_BIK, bankName=ALFA_NAME,
            phoneNumber=spec.phone, maskedCardNumber=card.masked_pan or "",
        )
        if plan.kind == "purchase":
            merchant = plan.merchant
            mcc, title = merchant.mcc, merchant.title
            category = merchant.category()
            terminal = Terminal(
                number=str(rng.randint(10**8, 10**9 - 1)), name=merchant.title, city=merchant.city, countryCode=merchant.country,
            )
            active = {code: programs[code] for code in merchant.loyalty if code in programs}
            accruals = accrue(plan.amount_k, mcc, card, active, state)
            loyalty = loyalty_field(accruals)
            if accruals:
                per_op[op_id] = accruals
        elif plan.kind == "income":
            direction, typ, title, sender = "INCOME", "I01", plan.title, plan.party
        else:
            typ, title, comment, cat_key = _KIND[plan.kind]
            category = OP_CATEGORIES[cat_key]
            if cat_key == "cash":
                mcc, cashout = "6011", True
                terminal = Terminal(
                    number=str(rng.randint(10**8, 10**9 - 1)),
                    name=rng.choice(ATM_OWN if plan.kind == "cash_own_atm" else ATM_OTHER),
                    city="Moscow",
                )
            else:
                name, bank, bik = rng.choice(FRIENDS)
                recipient, other_client = Party(name=name, bankName=bank, bankBik=bik), True
            fee = calc_fee(tariffs[card.tariff].rule(plan.kind), plan.amount_k, used[(card.card_id, plan.kind)]).fee_k
            used[(card.card_id, plan.kind)] += plan.amount_k

        ops.append(Operation(
            id=op_id, dateTime=_stamp(plan.when), title=title, amount=amt(plan.amount_k), comment=comment, mcc=mcc,
            category=OpCategory(id=category.id, name=category.name) if category else None,
            direction=direction, loyalty=loyalty, type=typ, terminal=terminal, sender=sender, recipient=recipient,
            fee=fee, isAnotherClient=other_client, cashout=cashout, kind=plan.kind, card_id=card.card_id,
            loyalty_programs=list(plan.merchant.loyalty) if plan.merchant else [],
        ))
    return ops, per_op


def _accounts(ops: list[Operation], profile: UserProfile, spec: PersonaSpec) -> list[dict]:
    """Счета карт в формате /accounts. Стартовый остаток подобран так, чтобы после любой операции оставался reserve."""
    out = []
    for card in profile.alfa_cards:
        running = lowest = 0
        for op in ops:
            if op.card_id == card.card_id:
                running += op.kop if op.direction == "INCOME" else -op.kop - (op.fee or 0)
                lowest = min(lowest, running)
        out.append({
            "mnemonic": f"{card.name} {card.account_number[-4:]}",
            "number": card.account_number,
            "type": "EE",
            "typeDescription": "Текущий счёт ФЛ (НРБ)",
            "status": "ACTIVE",
            "dateCreated": _ACCOUNT_OPENED.get(spec.id, "2019-01-01"),
            "balance": {"currency": "RUR", "minorUnits": 100, "holds": 0, "amount": spec.reserve - lowest + running},
        })
    return out


def _bonus(
    ops: list[Operation],
    per_op: dict[str, list[Accrual]],
    profile: UserProfile,
    programs: dict[str, LoyaltyProgram],
    today: date,
    rng: random.Random,
) -> tuple[list[BonusAccount], list[BonusTransaction]]:
    """Бонусные счета и история начислений — из тех же операций, что и в выписке."""
    cards = {c.card_id: c for c in profile.alfa_cards}
    numbers: dict[str, str] = {}
    by_month: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    for op in ops:
        for accrual in per_op.get(op.id, ()):
            if accrual.program not in numbers:
                numbers[accrual.program] = f"1419{rng.randint(10**12, 10**13 - 1)}"
            by_month[accrual.program][op.month] += accrual.amount_k

    accounts = []
    for program, number in numbers.items():
        if program.startswith("card:"):
            title, type_id = f"Кэшбэк {cards[program[5:]].name}", "301"  # название продукта — без кавычек (редполитика)
        else:
            code = program.removeprefix("loyalty:")
            title, type_id = programs[code].title, programs[code].type_id
        balance = sum(value for m, value in by_month[program].items() if payout_date(m) <= today)
        accounts.append(BonusAccount(accountNumber=number, typeDescription=title, typeId=type_id, balanceAmount=amt(balance)))

    transactions = [
        BonusTransaction(
            title=op.title, account=f"****{cards[op.card_id].last4}", reference=op.id,
            cashbackPercent=float(accrual.percent), cashbackAmount=amt(accrual.amount_k), bonusAccountNumber=numbers[accrual.program],
        )
        for op in ops
        for accrual in per_op.get(op.id, ())
    ]
    return accounts, transactions


def generate_persona(spec: PersonaSpec, today: date, seed: int) -> dict:
    """Снимок данных персоны на дату today. Одинаковые (spec, today, seed) — одинаковые данные."""
    profile = load_profile(spec.id)
    tariffs, programs = load_tariffs(), load_loyalty_programs()
    rng = random.Random(f"{seed}:{spec.id}")
    plans = _plans(spec, rng, today)
    ops, per_op = _realize(spec, profile, plans, tariffs, programs, rng)
    accounts = _accounts(ops, profile, spec)
    bonus_accounts, transactions = _bonus(ops, per_op, profile, programs, today, rng)
    return {
        "persona": spec.id,
        "as_of": today.isoformat(),
        "owner": {"name": spec.full_name, "phone": spec.phone},
        "operations": [op.model_dump() for op in ops],
        "accounts": accounts,
        "bonus_accounts": [a.model_dump() for a in bonus_accounts],
        "bonus_transactions": [t.model_dump() for t in transactions],
    }


def spec_by_id(persona_id: str) -> PersonaSpec:
    return next(p for p in PERSONAS if p.id == persona_id)


def generate_all(today: date | None = None, seed: int | None = None) -> dict[str, dict]:
    today, seed = today or config.demo_date(), seed or config.SEED
    return {spec.id: generate_persona(spec, today, seed) for spec in PERSONAS}


def load_or_generate(persona_id: str) -> dict:
    """Данные персоны: из data/generated, а если их нет или дата демо другая — генерируем и сохраняем."""
    path = config.GENERATED_DIR / f"{persona_id}.json"
    as_of = config.demo_date().isoformat()
    if path.exists():
        data = json.loads(path.read_text(encoding="utf-8"))
        if data.get("as_of") == as_of:
            return data
    data = generate_persona(spec_by_id(persona_id), config.demo_date(), config.SEED)
    config.GENERATED_DIR.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    return data
