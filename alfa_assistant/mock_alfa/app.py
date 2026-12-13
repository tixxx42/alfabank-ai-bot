"""Mock API Альфы: операции, бонусные счета, история начислений, счета и лимиты.

Структуры повторяют раздел 4 ТЗ: суммы {value, currency, minorUnits} в копейках.
Персона выбирается заголовком X-Persona-Id или параметром persona; по умолчанию — первая из списка.
"""

from __future__ import annotations

import functools
from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, FastAPI, Header, HTTPException, Query
from pydantic import BaseModel

from .. import config
from ..domain import BonusAccount, BonusAccountDetail, BonusTransaction, Card, Operation, load_tariffs
from ..engine.fees import limits_payload, month_usage
from ..engine.summary import build_detail
from ..generator.operations import load_or_generate
from ..generator.personas import PERSONAS
from ..profiles import default_persona, list_personas, load_profile

DEFAULT_LIMIT, MAX_LIMIT = 100, 1000


class OperationsResponse(BaseModel):
    operations: list[Operation]


class LoyaltyAccountsResponse(BaseModel):
    loyaltyAccounts: list[BonusAccount]


class BonusTransactionsRequest(BaseModel):
    references: list[str] | None = None
    startDate: date
    endDate: date


class BonusTransactionsResponse(BaseModel):
    transactions: list[BonusTransaction]


class Balance(BaseModel):
    currency: str
    minorUnits: int
    holds: int
    amount: int


class Account(BaseModel):
    mnemonic: str
    number: str
    type: str
    typeDescription: str
    status: str
    dateCreated: date
    balance: Balance


class AccountsResponse(BaseModel):
    accounts: list[Account]


class PersonaInfo(BaseModel):
    id: str
    title: str
    description: str


class PersonasResponse(BaseModel):
    as_of: str
    default: str
    personas: list[PersonaInfo]


@dataclass(frozen=True)
class PersonaData:
    """Снимок данных персоны, готовый для выдачи."""

    as_of: date
    operations: list[Operation]
    accounts: list[dict]
    bonus_accounts: list[BonusAccount]
    bonus_transactions: list[BonusTransaction]
    cards: list[Card]
    op_day: dict[str, date]  # id операции → дата


@functools.lru_cache(maxsize=None)
def persona_data(persona_id: str) -> PersonaData:
    raw = load_or_generate(persona_id)
    operations = [Operation.model_validate(o) for o in raw["operations"]]
    return PersonaData(
        as_of=date.fromisoformat(raw["as_of"]),
        operations=operations,
        accounts=raw["accounts"],
        bonus_accounts=[BonusAccount.model_validate(a) for a in raw["bonus_accounts"]],
        bonus_transactions=[BonusTransaction.model_validate(t) for t in raw["bonus_transactions"]],
        cards=load_profile(persona_id).alfa_cards,
        op_day={op.id: date.fromisoformat(op.dateTime[:10]) for op in operations},
    )


def create_app() -> FastAPI:
    app = FastAPI(
        title="Mock Alfa API",
        version="0.1.0",
        description="Мок B2C-эндпоинтов Альфы для демо ассистента. Все данные вымышленные.",
    )

    def persona_id(
        x_persona_id: str | None = Header(default=None),
        persona: str | None = Query(default=None),
    ) -> str:
        pid = persona or x_persona_id or default_persona()
        if pid not in {spec.id for spec in PERSONAS}:
            raise HTTPException(status_code=404, detail=f"Персона «{pid}» не найдена")
        return pid

    @app.get("/health")
    def health() -> dict:
        return {"status": "ok", "as_of": config.demo_date().isoformat()}

    @app.get("/demo/personas", response_model=PersonasResponse)
    def personas() -> PersonasResponse:
        return PersonasResponse(as_of=config.demo_date().isoformat(), default=default_persona(), personas=list_personas())

    router = APIRouter(prefix="/api/pp/v1")

    @router.get("/operations", response_model=OperationsResponse)
    def operations(
        pid: str = Depends(persona_id),
        dateFrom: date | None = None,
        dateTo: date | None = None,
        accounts: list[str] | None = Query(default=None, alias="accounts[]"),
        cards: list[str] | None = Query(default=None, alias="cards[]"),
        plain_cards: list[str] | None = Query(default=None, alias="cards"),
        operationDirection: Literal["INCOME", "EXPENSE"] | None = None,
        offset: int = Query(default=0, ge=0),
        limit: int = Query(default=DEFAULT_LIMIT, ge=1, le=MAX_LIMIT),
    ) -> OperationsResponse:
        data = persona_data(pid)
        card_accounts = {c.card_id: c.account_number for c in data.cards}
        wanted_cards = set(cards or []) | set(plain_cards or [])
        selected = [
            op for op in data.operations
            if (dateFrom is None or op.dateTime[:10] >= dateFrom.isoformat())
            and (dateTo is None or op.dateTime[:10] <= dateTo.isoformat())
            and (operationDirection is None or op.direction == operationDirection)
            and (not wanted_cards or op.card_id in wanted_cards)
            and (not accounts or card_accounts.get(op.card_id) in accounts)
        ]
        selected.sort(key=lambda op: op.dateTime, reverse=True)  # сначала свежие
        return OperationsResponse(operations=selected[offset: offset + limit])

    @router.get("/bonus-accounts", response_model=LoyaltyAccountsResponse)
    def bonus_accounts(pid: str = Depends(persona_id)) -> LoyaltyAccountsResponse:
        return LoyaltyAccountsResponse(loyaltyAccounts=persona_data(pid).bonus_accounts)

    @router.get("/bonus-accounts/{account_number}", response_model=BonusAccountDetail)
    def bonus_account(account_number: str, pid: str = Depends(persona_id)) -> BonusAccountDetail:
        data = persona_data(pid)
        account = next((a for a in data.bonus_accounts if a.accountNumber == account_number), None)
        if account is None:
            raise HTTPException(status_code=404, detail="Бонусный счёт не найден")
        by_month: dict[str, int] = defaultdict(int)
        for t in data.bonus_transactions:
            if t.bonusAccountNumber == account_number:
                by_month[data.op_day[t.reference].strftime("%Y-%m")] += t.cashbackAmount.value
        return build_detail(account, by_month, data.as_of)

    @router.post("/bonus-account-transactions", response_model=BonusTransactionsResponse)
    def bonus_transactions(body: BonusTransactionsRequest, pid: str = Depends(persona_id)) -> BonusTransactionsResponse:
        data = persona_data(pid)
        wanted = set(body.references or [])
        found = [
            t for t in data.bonus_transactions
            if (not wanted or t.reference in wanted) and body.startDate <= data.op_day[t.reference] <= body.endDate
        ]
        return BonusTransactionsResponse(transactions=found)

    @router.get("/accounts", response_model=AccountsResponse)
    def accounts(pid: str = Depends(persona_id)) -> AccountsResponse:
        return AccountsResponse(accounts=[Account.model_validate(a) for a in persona_data(pid).accounts])

    @router.get("/limits/general")
    def limits(card_id: str | None = None, pid: str = Depends(persona_id)) -> dict:
        data = persona_data(pid)
        card = next((c for c in data.cards if c.card_id == card_id), None) if card_id else next(iter(data.cards), None)
        if card is None:
            raise HTTPException(status_code=404, detail="Карта Альфы не найдена")
        tariff = load_tariffs()[card.tariff]
        usage = month_usage(data.operations, data.as_of.strftime("%Y-%m"), card.card_id)
        return limits_payload(tariff, usage)

    app.include_router(router)
    return app


app = create_app()
