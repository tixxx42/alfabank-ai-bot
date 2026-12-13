"""Модели данных: профиль карт, тарифы, программы лояльности и объекты API Альфы.

Структуры с дев-портала (раздел 4 ТЗ) повторяем близко, но не на 100%: служебные поля мока
помечены комментариями. Все суммы — объекты Amount, value в копейках.
"""

from __future__ import annotations

import json
from typing import Literal

from pydantic import BaseModel, Field, model_validator

from . import config

ALFA_BANK = "Альфа-Банк"

# Виды операций с комиссией → поле тарифа, в котором лежит правило.
RULE_FIELD = {
    "sbp_transfer": "transfers_other_bank_sbp",
    "card_transfer": "transfers_by_card_number",
    "cash_own_atm": "cash_own_atm",
    "cash_other_atm": "cash_other_atm",
}
OP_KINDS = {
    "sbp_transfer": "Перевод в другой банк по СБП",
    "card_transfer": "Перевод по номеру карты в другой банк",
    "cash_own_atm": "Снятие наличных в банкомате Альфа-Банка",
    "cash_other_atm": "Снятие наличных в банкомате другого банка",
}
GROUP_OF = {
    "sbp_transfer": "transfer",
    "card_transfer": "transfer",
    "cash_own_atm": "cash",
    "cash_other_atm": "cash",
}
OpKind = Literal["purchase", "income", "sbp_transfer", "card_transfer", "cash_own_atm", "cash_other_atm"]


class Amount(BaseModel):
    value: int
    currency: str = "RUR"
    minorUnits: int = 100


def amt(value_k: int) -> Amount:
    return Amount(value=int(value_k))


# ---- Профиль карт (user_cards.json) ----


class Category(BaseModel):
    """Категория кэшбэка: название, её MCC и процент."""

    name: str
    mcc: list[str]
    percent: float


class CashbackTerms(BaseModel):
    base_percent: float = 0
    monthly_cap: int | None = None  # лимит кэшбэка по категориям за месяц, копейки; None — без лимита
    base_monthly_cap: int | None = None  # лимит базового кэшбэка за месяц, копейки
    selected_categories: list[Category] = Field(default_factory=list)
    available_categories_next_month: list[Category] = Field(default_factory=list)
    choose_count: int = 0


class Card(BaseModel):
    card_id: str
    bank: str
    name: str
    tariff: str
    masked_pan: str | None = None  # только у карт Альфы: по нему операция в выписке привязана к карте
    account_number: str | None = None
    cashback: CashbackTerms = Field(default_factory=CashbackTerms)
    loyalty_links: list[str] = Field(default_factory=list)  # коды программ из loyalty_programs.json

    @property
    def is_alfa(self) -> bool:
        return self.bank == ALFA_BANK

    @property
    def last4(self) -> str:
        return (self.masked_pan or "")[-4:]


class UserProfile(BaseModel):
    user_id: str
    cards: list[Card]

    def card(self, card_id: str | None) -> Card | None:
        return next((c for c in self.cards if c.card_id == card_id), None)

    @property
    def alfa_cards(self) -> list[Card]:
        return [c for c in self.cards if c.is_alfa]


# ---- Тарифы (tariffs.json) ----


class FeeRule(BaseModel):
    """Правило комиссии за месяц.

    free_per_month — бесплатный оборот в месяц; дальше процент (от всей суммы или только от превышения — on_excess_only).
    min_free_operation / small_operation_fee — операция меньше этой суммы не бесплатна даже в пределах лимита
    (у Т-Банка в чужих банкоматах бесплатно только от 5 000 ₽ за операцию).
    """

    free_per_month: int = 0
    fee_percent: float = 0
    fee_min: int = 0
    fee_max: int | None = None
    flat_fee: int = 0  # фиксированная комиссия, если в тарифе написано «fee»
    on_excess_only: bool = False
    min_free_operation: int = 0
    small_operation_fee: int = 0

    @model_validator(mode="before")
    @classmethod
    def _tz_field_names(cls, raw):
        # В ТЗ поля названы fee / fee_percent_after — приводим к одному виду.
        if isinstance(raw, dict):
            raw = dict(raw)
            if "fee" in raw:
                raw["flat_fee"] = raw.pop("fee")
            if "fee_percent_after" in raw and "fee_percent" not in raw:
                raw["fee_percent"] = raw.pop("fee_percent_after")
            raw.pop("fee_percent_after", None)
        return raw


class Tariff(BaseModel):
    bank: str
    title: str = ""
    source: str
    as_of: str
    notes: str = ""
    transfers_other_bank_sbp: FeeRule = Field(default_factory=FeeRule)
    transfers_by_card_number: FeeRule = Field(default_factory=FeeRule)
    cash_own_atm: FeeRule = Field(default_factory=FeeRule)
    cash_other_atm: FeeRule = Field(default_factory=FeeRule)

    def rule(self, kind: str) -> FeeRule:
        return getattr(self, RULE_FIELD[kind])


# ---- Программы лояльности (loyalty_programs.json) ----


class LoyaltyProgram(BaseModel):
    title: str
    type_id: str  # typeId бонусного счёта в API
    mcc: list[str]
    percent: float
    monthly_cap: int | None = None


# ---- Объекты API Альфы ----


class OpCategory(BaseModel):
    id: str
    name: str


class Loyalty(BaseModel):
    title: str
    percent: float
    amount: Amount


class Terminal(BaseModel):
    number: str
    name: str
    city: str
    countryCode: str = "RU"


class Party(BaseModel):
    name: str = ""
    accountNumber: str = ""
    bankBik: str = ""
    bankName: str = ""
    phoneNumber: str = ""
    maskedCardNumber: str = ""


class Operation(BaseModel):
    id: str
    dateTime: str
    title: str
    amount: Amount
    comment: str | None = None
    mcc: str | None = None
    category: OpCategory | None = None
    direction: Literal["INCOME", "EXPENSE"]
    loyalty: Loyalty | None = None
    status: str = "SUCCESS"
    type: str = "A01"
    terminal: Terminal | None = None
    sender: Party | None = None
    recipient: Party | None = None
    fee: int | None = None  # в копейках, как и остальные суммы
    isAnotherClient: bool = False
    cashout: bool = False
    # Служебные поля мока — в формате портала их нет.
    kind: OpKind = "purchase"
    card_id: str | None = None
    loyalty_programs: list[str] = Field(default_factory=list)  # программы лояльности, действовавшие у мерчанта

    @property
    def kop(self) -> int:
        return self.amount.value

    @property
    def month(self) -> str:
        return self.dateTime[:7]


class BonusAccount(BaseModel):
    accountNumber: str
    typeDescription: str
    typeId: str
    balanceAmount: Amount


class DatedAmount(BaseModel):
    amount: Amount
    payOutDate: str


class BonusPayment(BaseModel):
    period: str  # MMYYYY
    status: str  # PAST | FUTURE
    amount: Amount


class CashbackForecast(BaseModel):
    totalActivePeriodAmount: DatedAmount
    totalIntermediatePeriodAmount: DatedAmount


class CashbackStatistic(BaseModel):
    payments: list[BonusPayment]


class OverallCashback(BaseModel):
    amount: Amount
    description: str


class BonusAccountDetail(BaseModel):
    cashbackAccount: BonusAccount
    cashbackForecast: CashbackForecast
    cashbackStatistic: CashbackStatistic
    overallCashback: OverallCashback


class BonusTransaction(BaseModel):
    title: str
    account: str
    reference: str
    cashbackPercent: float
    cashbackAmount: Amount
    bonusAccountNumber: str = ""  # служебное: различает бонусы карты и программы лояльности


# ---- Загрузка файлов ----


def load_tariffs() -> dict[str, Tariff]:
    raw = json.loads(config.TARIFFS_FILE.read_text(encoding="utf-8"))
    return {key: Tariff.model_validate(value) for key, value in raw.items() if not key.startswith("_")}


def load_loyalty_programs() -> dict[str, LoyaltyProgram]:
    raw = json.loads(config.LOYALTY_FILE.read_text(encoding="utf-8"))
    return {key: LoyaltyProgram.model_validate({**value, "type_id": value.get("typeId", "")}) for key, value in raw.items()}


__all__ = [
    "ALFA_BANK", "GROUP_OF", "OP_KINDS", "RULE_FIELD", "OpKind",
    "Amount", "amt", "Category", "CashbackTerms", "Card", "UserProfile",
    "FeeRule", "Tariff", "LoyaltyProgram",
    "OpCategory", "Loyalty", "Terminal", "Party", "Operation",
    "BonusAccount", "DatedAmount", "BonusPayment", "CashbackForecast", "CashbackStatistic",
    "OverallCashback", "BonusAccountDetail", "BonusTransaction",
    "load_tariffs", "load_loyalty_programs",
]
