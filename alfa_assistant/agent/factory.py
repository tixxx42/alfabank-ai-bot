"""Модель по выбору: удалённый сервер по API-ключу (по умолчанию), локальная Ollama или «офлайн-модель»,
когда ни одна недоступна, — и агент отвечает по правилам и шаблонам."""

from __future__ import annotations

from pathlib import Path

from .. import config
from .agent import Agent, DialogLog
from .bank import BankClient
from .llm import LLMError, OllamaLLM, RemoteLLM
from ..stores.client import StoreHub


class OfflineLLM:
    """Стоит вместо модели, когда ни ключа, ни Ollama нет: каждое обращение — ошибка, и агент уходит в резервный маршрутизатор."""

    def __init__(self, reason: str):
        self.reason = reason

    @property
    def name(self) -> str:
        return "offline"

    def available(self) -> bool:
        return False

    def chat(self, messages: list[dict], tools: list) -> dict:
        raise LLMError(self.reason)


def default_llm(model: str | None = None):
    """ALFA_LLM выбирает: «remote» — сервер по ключу (по умолчанию), «ollama» — локальная модель.
    Без ключа — запасом локальная Ollama; нет и её — офлайн-правила."""
    if config.llm_backend() == "ollama":
        llm = OllamaLLM(model=model)
        return llm if llm.available() else OfflineLLM(
            f"Ollama не запущена или модель «{llm.model}» не скачана ({llm.host}). Ответ собран по правилам, без LLM."
        )
    remote = RemoteLLM(model=model)
    if remote.available():
        return remote
    local = OllamaLLM(model=model)
    if local.available():
        return local  # ключа нет, но работает локальная модель
    return OfflineLLM(
        f"Нет ключа API для удалённой модели ({remote.base_url}) и Ollama не запущена. Ответ собран по правилам, без LLM."
    )


def create_agent(persona_id: str | None = None, hub: StoreHub | None = None, llm=None, log_path: Path | None = None) -> Agent:
    """Агент для персоны: подключает магазины (MCP) и мок банка. hub можно передать общий — он живёт один на процесс."""
    hub = hub or StoreHub()
    hub.start()
    return Agent(BankClient(persona_id=persona_id), llm=llm or default_llm(), hub=hub, log=DialogLog(log_path))
