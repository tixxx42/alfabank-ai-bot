"""Общие фикстуры: демо-снимок данных (генерируется, если его нет), профили, тарифы."""

from __future__ import annotations

import pytest

from alfa_assistant import config
from alfa_assistant.agent.llm import FakeLLM
from alfa_assistant.domain import Operation, load_loyalty_programs, load_tariffs
from alfa_assistant.generator.catalogs import load_or_generate_stores
from alfa_assistant.generator.operations import full_months, load_or_generate
from alfa_assistant.generator.personas import PERSONAS
from alfa_assistant.profiles import load_profile

PERSONA_IDS = tuple(spec.id for spec in PERSONAS)


@pytest.fixture(scope="session")
def today():
    return config.demo_date()


@pytest.fixture(scope="session")
def months(today):
    return full_months(today)


@pytest.fixture(scope="session")
def snapshot():
    """Данные персон — те же, что отдаёт мок банка."""
    return {pid: load_or_generate(pid) for pid in PERSONA_IDS}


@pytest.fixture(scope="session")
def ops(snapshot):
    return {pid: [Operation.model_validate(o) for o in data["operations"]] for pid, data in snapshot.items()}


@pytest.fixture(scope="session")
def profiles(snapshot):
    return {pid: load_profile(pid) for pid in snapshot}


@pytest.fixture(scope="session")
def tariffs():
    return load_tariffs()


@pytest.fixture(scope="session")
def programs():
    return load_loyalty_programs()


@pytest.fixture(scope="session")
def catalogs():
    return load_or_generate_stores()


@pytest.fixture(scope="session")
def hub():
    """Подключение к трём MCP-серверам магазинов по настоящему протоколу."""
    from alfa_assistant.stores.client import StoreHub

    with StoreHub() as instance:
        yield instance


@pytest.fixture(scope="session")
def mock_app():
    from alfa_assistant.mock_alfa.app import create_app

    return create_app()


@pytest.fixture(scope="session")
def bank_factory(mock_app):
    """Клиент мока банка поверх приложения в памяти — без запущенного сервера."""
    from fastapi.testclient import TestClient
    from alfa_assistant.agent.bank import BankClient

    def make(persona_id: str = "student") -> BankClient:
        return BankClient(persona_id=persona_id, client=TestClient(mock_app, base_url="http://mock"))

    return make


@pytest.fixture
def agent_factory(bank_factory, hub, tmp_path):
    from alfa_assistant.agent.agent import Agent, DialogLog

    def make(persona_id="student", llm=None, max_steps=8) -> Agent:
        return Agent(bank_factory(persona_id), llm=llm or FakeLLM(), hub=hub, max_steps=max_steps, log=DialogLog(tmp_path / "dialog.jsonl"))

    return make
