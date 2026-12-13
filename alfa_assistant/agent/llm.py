"""LLM с tool calling: удалённый сервер по OpenAI-совместимому API, локальная Ollama по HTTP и подставная модель для тестов."""

from __future__ import annotations

import json
import os
import re
import uuid
from typing import Any

import httpx

from .. import config


class LLMError(RuntimeError):
    """Модель недоступна или ответила ошибкой."""


def to_ollama_tools(tools: list) -> list[dict]:
    """Инструменты в формате OpenAI/Ollama — один и тот же формат подходит обоим клиентам."""
    return [{"type": "function", "function": {"name": t.name, "description": t.description, "parameters": t.parameters}} for t in tools]


_THINK = re.compile(r"<think>.*?</think>", re.DOTALL)  # модели Qwen иногда пишут размышления в тексте ответа


def to_openai_messages(messages: list[dict]) -> list[dict]:
    """Диалог агента в формат OpenAI: у результата инструмента появляется tool_call_id, аргументы вызова — строкой."""
    out: list[dict] = []
    waiting: list[str] = []  # id вызовов, которые ждут своего результата
    for message in messages:
        role = message.get("role")
        if role == "tool":
            out.append({"role": "tool", "tool_call_id": waiting.pop(0) if waiting else "call_0", "content": str(message.get("content") or "")})
        elif role == "assistant" and message.get("tool_calls"):
            calls = []
            for call in message["tool_calls"]:
                function = call.get("function") or {}
                arguments = function.get("arguments")
                body = {
                    "name": function.get("name"),
                    "arguments": arguments if isinstance(arguments, str) else json.dumps(arguments or {}, ensure_ascii=False),
                }
                calls.append({"id": call.get("id") or f"call_{uuid.uuid4().hex[:8]}", "type": "function", "function": body})
                waiting.append(calls[-1]["id"])
            out.append({"role": "assistant", "content": message.get("content") or "", "tool_calls": calls})
        else:
            out.append({"role": role, "content": str(message.get("content") or "")})
    return out


class RemoteLLM:
    """Модель на сервере по OpenAI-совместимому API: POST {base_url}/chat/completions с инструментами."""

    def __init__(self, model: str | None = None, base_url: str | None = None, api_key: str | None = None, timeout: float = 300.0):
        self.model = model or config.llm_model()
        self.base_url = (base_url or config.llm_base_url()).rstrip("/")
        self.key = api_key or config.llm_api_key()
        self.timeout = timeout
        self.origin = self.base_url.split("//", 1)[-1].split("/", 1)[0]  # «ai.lite.rent» — подпись модели в интерфейсе

    @property
    def name(self) -> str:
        return f"remote:{self.model}"

    def available(self) -> bool:
        return bool(self.key)

    def chat(self, messages: list[dict], tools: list[dict]) -> dict:
        """Одно обращение к модели: возвращает сообщение ассистента (content и/или tool_calls).
        tools — уже в формате OpenAI (to_ollama_tools); список нужен в каждом запросе, иначе
        сервер не включает разбор вызовов, и модель пишет вызов текстом."""
        payload: dict[str, Any] = {
            "model": self.model, "messages": to_openai_messages(messages), "tools": tools,
            "temperature": 0, "stream": False,
        }
        headers = {"Authorization": f"Bearer {self.key}"}
        try:
            response = httpx.post(f"{self.base_url}/chat/completions", json=payload, headers=headers, timeout=self.timeout)
            response.raise_for_status()
            data = response.json()
        except httpx.HTTPStatusError as exc:
            raise LLMError(f"Удалённая модель отклонила запрос ({exc.response.status_code}): {exc.response.text[:200]}") from exc
        except httpx.HTTPError as exc:
            raise LLMError(f"Удалённая модель недоступна ({self.base_url}): {exc}") from exc
        except ValueError as exc:
            raise LLMError(f"Удалённая модель вернула не JSON: {exc}") from exc
        try:
            message = data["choices"][0]["message"]
        except (KeyError, IndexError, TypeError) as exc:
            raise LLMError(f"В ответе модели нет сообщения: {json.dumps(data, ensure_ascii=False)[:200]}") from exc
        content = _THINK.sub("", message.get("content") or "").strip()
        for call in message.get("tool_calls") or []:
            function = call.setdefault("function", {})
            if isinstance(function.get("arguments"), str):  # аргументы приходят строкой JSON
                function["arguments"] = _parse_arguments(function["arguments"])
            call.setdefault("id", f"call_{uuid.uuid4().hex[:8]}")  # без id результат не привязать к вызову
        return {"role": "assistant", "content": content, "tool_calls": message.get("tool_calls") or []}


class OllamaLLM:
    """Локальная модель через POST /api/chat с инструментами."""

    def __init__(self, model: str | None = None, host: str | None = None, timeout: float = 300.0, think: bool | None = None, context: int | None = None):
        self.model = model or config.ollama_model()
        self.host = (host or config.ollama_host()).rstrip("/")
        self.timeout = timeout
        self._think = think if think is not None else config.getenv("ALFA_THINK", "false").lower() == "true"
        self.context = context or config.ollama_context()

    @property
    def name(self) -> str:
        return f"ollama:{self.model}"

    def available(self) -> bool:
        try:
            response = httpx.get(f"{self.host}/api/tags", timeout=5.0)
            response.raise_for_status()
            return any(m.get("name") == self.model or m.get("model") == self.model for m in response.json().get("models", []))
        except (httpx.HTTPError, ValueError):
            return False

    def chat(self, messages: list[dict], tools: list[dict]) -> dict:
        """Одно обращение к модели: возвращает сообщение ассистента (content и/или tool_calls).
        tools — уже в формате Ollama (to_ollama_tools)."""
        payload: dict[str, Any] = {
            "model": self.model, "messages": messages, "tools": tools,
            "stream": False, "options": {"temperature": 0, "num_ctx": self.context},  # контекст просим явно: дефолт Ollama режет диалог
        }
        if not self._think:
            payload["think"] = False  # режим размышлений выключен: ответы короче и быстрее
        try:
            response = httpx.post(f"{self.host}/api/chat", json=payload, timeout=self.timeout)
            if response.status_code == 400 and "think" in payload:  # старая версия Ollama не знает параметр
                payload.pop("think", None)
                response = httpx.post(f"{self.host}/api/chat", json=payload, timeout=self.timeout)
            response.raise_for_status()
            message = response.json().get("message") or {}
        except httpx.HTTPError as exc:
            raise LLMError(f"Ollama недоступна по адресу {self.host} ({exc})") from exc
        except ValueError as exc:
            raise LLMError(f"Ollama вернула не JSON: {exc}") from exc
        for call in message.get("tool_calls") or []:
            function = call.setdefault("function", {})
            if isinstance(function.get("arguments"), str):  # аргументы иногда приходят строкой
                function["arguments"] = _parse_arguments(function["arguments"])
        return message


def _parse_arguments(raw: str) -> dict:
    try:
        value = json.loads(raw)
        return value if isinstance(value, dict) else {"value": value}
    except ValueError:
        return {}


class FakeLLM:
    """Подставная модель: отвечает по заготовленному сценарию. Для тестов агента без Ollama."""

    def __init__(self, script: list[dict] | None = None, fail: Exception | None = None):
        self.script = list(script or [])
        self.calls: list[list[dict]] = []
        self.fail = fail  # если задано — каждое обращение падает с этой ошибкой (модель недоступна)

    @property
    def name(self) -> str:
        return "fake"

    def available(self) -> bool:
        return True

    def chat(self, messages: list[dict], tools: list) -> dict:
        self.calls.append([dict(m) for m in messages])
        if self.fail is not None:
            raise self.fail
        if not self.script:
            return {"role": "assistant", "content": ""}
        message = self.script.pop(0)
        content = message.get("content")
        if isinstance(content, str) and content.startswith("$template"):
            # шаблонный ответ по последнему результату инструмента; «$template+wrong» — с придуманным числом
            from . import templates

            last = next(m for m in reversed(messages) if m["role"] == "tool")
            text = templates.RENDERERS[last["tool_name"]](json.loads(last["content"]))
            message = {**message, "content": text + (" Итого со скидкой 999 ₽." if content == "$template+wrong" else "")}
        return message


def tool_call(name: str, arguments: dict) -> dict:
    return {"role": "assistant", "content": "", "tool_calls": [{"type": "function", "function": {"name": name, "arguments": arguments}}]}
