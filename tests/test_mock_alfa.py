from datetime import date

import pytest
from fastapi.testclient import TestClient

from alfa_assistant.dates import payout_date
from alfa_assistant.domain import load_tariffs
from alfa_assistant.formatting import rub_to_kop
from alfa_assistant.mock_alfa.app import create_app

K = rub_to_kop


@pytest.fixture(scope="module")
def client():
    with TestClient(create_app()) as c:
        yield c


def test_health_and_personas(client):
    body = client.get("/health").json()
    assert body["status"] == "ok"
    listing = client.get("/demo/personas").json()
    assert {p["id"] for p in listing["personas"]} == {"student", "couple", "pensioner", "multibank"}
    assert listing["default"] == "student"


def test_operations_alfa_shape(client):
    body = client.get("/api/pp/v1/operations", params={"dateFrom": "2026-10-01", "dateTo": "2026-10-31"}).json()
    ops = body["operations"]
    assert 0 < len(ops) <= 100  # пагинация по умолчанию
    op = ops[0]
    assert set(op) >= {"id", "dateTime", "title", "amount", "mcc", "category", "direction", "loyalty", "status", "type", "terminal", "sender", "recipient", "fee", "isAnotherClient", "cashout"}
    assert op["amount"] == {"value": op["amount"]["value"], "currency": "RUR", "minorUnits": 100}
    assert op["category"]["id"].isdigit() and len(op["category"]["id"]) == 5
    assert op["sender"]["bankName"] == "Альфа Банк" and "X" in op["sender"]["maskedCardNumber"]
    assert all("2026-10-01" <= o["dateTime"][:10] <= "2026-10-31" for o in ops)
    assert [o["dateTime"] for o in ops] == sorted((o["dateTime"] for o in ops), reverse=True)


def test_operations_filters_and_pagination(client):
    total = client.get("/api/pp/v1/operations", params={"limit": 1000}).json()["operations"]
    assert 100 <= len(total) <= 300
    first = client.get("/api/pp/v1/operations", params={"limit": 7}).json()["operations"]
    second = client.get("/api/pp/v1/operations", params={"limit": 7, "offset": 7}).json()["operations"]
    assert len(first) == 7 and first + second == total[:14]

    expenses = client.get("/api/pp/v1/operations", params={"operationDirection": "EXPENSE", "limit": 1000}).json()["operations"]
    incomes = client.get("/api/pp/v1/operations", params={"operationDirection": "INCOME", "limit": 1000}).json()["operations"]
    assert {o["direction"] for o in expenses} == {"EXPENSE"} and {o["direction"] for o in incomes} == {"INCOME"}

    account = client.get("/api/pp/v1/accounts").json()["accounts"][0]["number"]
    by_account = client.get("/api/pp/v1/operations", params={"accounts[]": account, "limit": 1000}).json()["operations"]
    assert by_account and len(by_account) == len(total)  # у студента одна карта Альфы
    assert client.get("/api/pp/v1/operations", params={"accounts[]": "40817810000000000000", "limit": 1000}).json()["operations"] == []
    assert client.get("/api/pp/v1/operations", params={"cards[]": "alfa_1", "limit": 1000}).json()["operations"] == total


def test_persona_switch_by_header(client):
    student = client.get("/api/pp/v1/accounts").json()["accounts"]
    couple = client.get("/api/pp/v1/accounts", headers={"X-Persona-Id": "couple"}).json()["accounts"]
    assert student[0]["number"] != couple[0]["number"]
    assert couple[0]["balance"]["amount"] > K(100000)
    assert client.get("/api/pp/v1/operations?persona=pensioner", params={"limit": 1000}).json()["operations"]
    assert client.get("/api/pp/v1/accounts", headers={"X-Persona-Id": "nobody"}).status_code == 404


def test_accounts_shape(client):
    account = client.get("/api/pp/v1/accounts").json()["accounts"][0]
    assert account["type"] == "EE" and account["status"] == "ACTIVE" and len(account["number"]) == 20
    assert account["balance"]["currency"] == "RUR" and account["balance"]["minorUnits"] == 100 and account["balance"]["holds"] == 0


def test_bonus_accounts_and_detail(client, today):
    accounts = client.get("/api/pp/v1/bonus-accounts").json()["loyaltyAccounts"]
    assert accounts and all({"accountNumber", "typeDescription", "typeId", "balanceAmount"} <= set(a) for a in accounts)
    detail = client.get(f"/api/pp/v1/bonus-accounts/{accounts[0]['accountNumber']}").json()
    forecast = detail["cashbackForecast"]
    assert forecast["totalActivePeriodAmount"]["payOutDate"] == payout_date("2026-11").isoformat()
    assert forecast["totalIntermediatePeriodAmount"]["payOutDate"] == payout_date("2026-12").isoformat()
    assert detail["overallCashback"]["description"] == "кэшбэк за всё время"
    periods = [(p["period"], p["status"]) for p in detail["cashbackStatistic"]["payments"]]
    assert periods == [("092026", "PAST"), ("102026", "PAST"), ("112026", "FUTURE"), ("122026", "FUTURE")]
    # накоплено = сентябрь + октябрь, ждёт выплаты = ноябрь, за декабрь — сколько успело начисляться
    by_period = {p["period"]: p["amount"]["value"] for p in detail["cashbackStatistic"]["payments"]}
    assert detail["cashbackAccount"]["balanceAmount"]["value"] == by_period["092026"] + by_period["102026"]
    assert forecast["totalActivePeriodAmount"]["amount"]["value"] == by_period["112026"]
    assert forecast["totalIntermediatePeriodAmount"]["amount"]["value"] == by_period["122026"]
    assert client.get("/api/pp/v1/bonus-accounts/0").status_code == 404


def test_bonus_transactions_by_references_and_dates(client):
    month = client.post("/api/pp/v1/bonus-account-transactions", json={"startDate": "2026-10-01", "endDate": "2026-10-31"}).json()
    txs = month["transactions"]
    assert txs and all({"title", "account", "reference", "cashbackPercent", "cashbackAmount"} <= set(t) for t in txs)
    assert txs[0]["account"].startswith("****") and txs[0]["cashbackAmount"]["currency"] == "RUR"

    references = [t["reference"] for t in txs[:3]]
    picked = client.post("/api/pp/v1/bonus-account-transactions", json={"references": references, "startDate": "2026-09-01", "endDate": "2026-12-02"}).json()
    assert {t["reference"] for t in picked["transactions"]} == set(references)

    ops = client.get("/api/pp/v1/operations", params={"dateFrom": "2026-10-01", "dateTo": "2026-10-31", "limit": 1000}).json()["operations"]
    cashback_in_statement = sum(o["loyalty"]["amount"]["value"] for o in ops if o["loyalty"])
    assert sum(t["cashbackAmount"]["value"] for t in txs) == cashback_in_statement  # выписка и бонусы согласованы


def test_limits_general(client, today):
    limits = client.get("/api/pp/v1/limits/general").json()
    assert set(limits) == {"oneTime", "day", "month"}
    month = limits["month"]
    assert set(month) == {"cashWithdrawals", "transfers"}
    sbp = month["transfers"]["limits"]["sbpToOtherBank"]
    free = load_tariffs()["alfa_debit_basic"].transfers_other_bank_sbp.free_per_month
    assert sbp["max"]["value"] == free and sbp["title"]
    # turnover — это суммы таких же операций с начала текущего месяца демо
    december = client.get("/api/pp/v1/operations", params={"dateFrom": today.replace(day=1).isoformat(), "limit": 1000}).json()["operations"]
    used = sum(o["amount"]["value"] for o in december if o["kind"] == "sbp_transfer")
    assert sbp["turnover"]["value"] == used and sbp["rest"]["value"] == free - used
    own = month["cashWithdrawals"]["limits"]["atmWithdrawals"]
    assert own["rest"]["value"] == own["max"]["value"] - sum(o["amount"]["value"] for o in december if o["kind"] == "cash_own_atm")
    assert own["isPersonal"] is False and own["type"] == "GENERAL"
    assert client.get("/api/pp/v1/limits/general", params={"card_id": "nope"}).status_code == 404


def test_x5_bonus_account_for_pensioner(client):
    accounts = client.get("/api/pp/v1/bonus-accounts", headers={"X-Persona-Id": "pensioner"}).json()["loyaltyAccounts"]
    x5 = next(a for a in accounts if a["typeId"] == "205")
    assert x5["typeDescription"] == "Лояльность X5" and x5["balanceAmount"]["value"] > 0
