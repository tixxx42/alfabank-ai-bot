"""Настоящие клиенты моделей (запрос, разбор ответа, ошибки) — без серверов: вместо них подставка."""

from __future__ import annotations

import copy

import httpx
import pytest

from alfa_assistant import config
from alfa_assistant.agent import factory, llm as llm_module
from alfa_assistant.agent.llm import LLMError, OllamaLLM, RemoteLLM, to_ollama_tools
from alfa_assistant.agent.tools import TOOLS

URL = "http://127.0.0.1:11434/api/chat"
MESSAGES = [{"role": "user", "content": "Сколько кэшбэка накопилось?"}]


@pytest.fixture
def server(monkeypatch):
    """Подставной сервер: отвечает по заготовке и запоминает, что ему отправили."""
    calls = {"sent": [], "replies": []}

    def post(url, json=None, timeout=None, headers=None):
        calls["sent"].append({"url": url, "json": copy.deepcopy(json), "headers": headers})  # копия: клиент правит запрос между попытками
        return calls["replies"].pop(0)(url)

    monkeypatch.setattr(llm_module.httpx, "post", post)
    return calls


def reply(status: int, body: dict):
    return lambda url: httpx.Response(status, json=body, request=httpx.Request("POST", url))


@pytest.fixture
def remote(monkeypatch):
    """Удалённый клиент с тестовым ключом: настоящие настройки из config не затрагиваются."""
    monkeypatch.setenv("ALFA_LLM_API_KEY", "test-key")
    return RemoteLLM()


def test_tools_reach_the_model_in_ollama_format(server):
    """Инструменты уходят одним списком словарей: второй проход по ним ронял настоящий диалог с моделью."""
    server["replies"] = [reply(200, {"message": {"role": "assistant", "content": "", "tool_calls": [
        {"type": "function", "function": {"name": "cashback_summary", "arguments": '{"x": 1}'}},
    ]}})]
    message = OllamaLLM(model="qwen3:8b").chat(MESSAGES, to_ollama_tools(TOOLS))
    sent = server["sent"][0]["json"]
    assert sent["model"] == "qwen3:8b" and sent["messages"] == MESSAGES
    assert sent["tools"] == to_ollama_tools(TOOLS) and [tool["function"]["name"] for tool in sent["tools"]] == [tool.name for tool in TOOLS]
    assert sent["stream"] is False and sent["think"] is False
    assert sent["options"]["temperature"] == 0 and sent["options"]["num_ctx"] >= 8192  # дефолт Ollama 4096 режет длинные результаты инструментов
    assert message["tool_calls"][0]["function"] == {"name": "cashback_summary", "arguments": {"x": 1}}  # аргументы строкой разобраны


def test_old_ollama_without_think_parameter_gets_a_second_request(server):
    server["replies"] = [reply(400, {"error": "unknown option think"}), reply(200, {"message": {"role": "assistant", "content": "Готово"}})]
    assert OllamaLLM().chat(MESSAGES, to_ollama_tools(TOOLS)) == {"role": "assistant", "content": "Готово"}
    assert len(server["sent"]) == 2  # первый отклонён — второй уходит без параметра think
    assert "think" in server["sent"][0]["json"] and "think" not in server["sent"][1]["json"]


def test_model_failures_become_llm_error(server):
    server["replies"] = [reply(500, {"error": "boom"})]
    with pytest.raises(LLMError, match="Ollama недоступна"):
        OllamaLLM().chat(MESSAGES, [])
    server["replies"] = [lambda url: (_ for _ in ()).throw(httpx.ConnectError("refused"))]
    with pytest.raises(LLMError, match="Ollama недоступна"):
        OllamaLLM().chat(MESSAGES, [])
    server["replies"] = [lambda url: httpx.Response(200, text="<html>", request=httpx.Request("POST", url))]
    with pytest.raises(LLMError, match="не JSON"):
        OllamaLLM().chat(MESSAGES, [])


def test_available_only_when_the_model_is_downloaded(monkeypatch):
    models = []
    monkeypatch.setattr(llm_module.httpx, "get", lambda url, timeout=None: httpx.Response(200, json={"models": models}, request=httpx.Request("GET", url)))
    llm = OllamaLLM(model="qwen3:8b")
    assert not llm.available()
    models[:] = [{"name": "qwen3:8b", "model": "qwen3:8b"}]
    assert llm.available() and llm.name == "ollama:qwen3:8b"


# --- удалённая модель (OpenAI-совместимый сервер) ---


def test_remote_tools_reach_the_server_with_the_key(server, remote):
    server["replies"] = [reply(200, {"choices": [{"message": {"role": "assistant", "content": "Готово"}}]})]
    message = remote.chat(MESSAGES, to_ollama_tools(TOOLS))
    sent = server["sent"][0]
    assert sent["url"] == f"{remote.base_url}/chat/completions" and sent["headers"]["Authorization"] == "Bearer test-key"
    assert sent["json"]["model"] == "Qwen" and sent["json"]["temperature"] == 0 and sent["json"]["stream"] is False
    assert sent["json"]["tools"] == to_ollama_tools(TOOLS)
    assert message == {"role": "assistant", "content": "Готово", "tool_calls": []}


def test_remote_conversation_is_converted_to_openai_format(server, remote):
    """Агент передаёт вызов с аргументами-словарём и результат с tool_name; сервер получает id, строку аргументов и tool_call_id."""
    server["replies"] = [reply(200, {"choices": [{"message": {"role": "assistant", "content": None, "tool_calls": [
        {"id": "srv-1", "type": "function", "function": {"name": "cashback_summary", "arguments": "{}"}},
    ]}}]})]
    first = remote.chat(MESSAGES, [])
    assert first["content"] == "" and first["tool_calls"][0]["function"]["arguments"] == {}  # строка JSON разобрана

    server["replies"] = [reply(200, {"choices": [{"message": {"role": "assistant", "content": "Ответ"}}]})]
    conversation = MESSAGES + [
        {"role": "assistant", "content": "", "tool_calls": [{"id": "srv-1", "type": "function", "function": {"name": "cashback_summary", "arguments": {}}}]},
        {"role": "tool", "content": '{"ok": true}', "tool_name": "cashback_summary"},  # так пишет агент
    ]
    remote.chat(conversation, [])
    sent = server["sent"][1]["json"]["messages"]
    assistant = next(m for m in sent if m["role"] == "assistant")
    assert assistant["tool_calls"][0]["id"] == "srv-1" and assistant["tool_calls"][0]["function"]["arguments"] == "{}"
    tool = sent[-1]
    assert tool == {"role": "tool", "tool_call_id": "srv-1", "content": '{"ok": true}'}  # tool_name заменён на id


def test_remote_without_id_and_with_thinking(server, remote):
    """Сервер прислал вызов без id — придумываем; размышления модели в тексте ответа вырезаются."""
    server["replies"] = [reply(200, {"choices": [{"message": {"role": "assistant", "content": "<think>долго думала</think>Ответ"}}]})]
    assert remote.chat(MESSAGES, [])["content"] == "Ответ"
    server["replies"] = [reply(200, {"choices": [{"message": {"role": "assistant", "content": "", "tool_calls": [
        {"type": "function", "function": {"name": "cashback_summary", "arguments": "{}"}},
    ]}}]})]
    call = remote.chat(MESSAGES, [])["tool_calls"][0]
    assert call["id"].startswith("call_")
    # второй ход: тот же вызов без id возвращается от агента — id совпадает с результатом
    server["replies"] = [reply(200, {"choices": [{"message": {"role": "assistant", "content": "Готово"}}]})]
    remote.chat(MESSAGES + [{"role": "assistant", "content": "", "tool_calls": [call]},
                            {"role": "tool", "content": "{}", "tool_name": "cashback_summary"}], [])
    sent = server["sent"][2]["json"]["messages"]
    assert sent[-1]["tool_call_id"] == sent[-2]["tool_calls"][0]["id"]


def test_remote_failures_become_llm_error(server, remote):
    server["replies"] = [reply(401, {"error": "bad key"})]
    with pytest.raises(LLMError, match="отклонила запрос \\(401\\)"):
        remote.chat(MESSAGES, [])
    server["replies"] = [lambda url: (_ for _ in ()).throw(httpx.ConnectError("refused"))]
    with pytest.raises(LLMError, match="Удалённая модель недоступна"):
        remote.chat(MESSAGES, [])
    server["replies"] = [lambda url: httpx.Response(200, text="<html>", request=httpx.Request("POST", url))]
    with pytest.raises(LLMError, match="не JSON"):
        remote.chat(MESSAGES, [])
    server["replies"] = [reply(200, {"choices": []})]
    with pytest.raises(LLMError, match="нет сообщения"):
        remote.chat(MESSAGES, [])


def test_remote_available_only_with_a_key(monkeypatch):
    monkeypatch.delenv("ALFA_LLM_API_KEY", raising=False)
    monkeypatch.setattr(config, "_DOTENV", {})  # настоящий .env проекта в тест не вмешивается
    assert not RemoteLLM().available()
    monkeypatch.setattr(config, "_DOTENV", {"ALFA_LLM_API_KEY": "sk-from-env-file"})
    llm = RemoteLLM()
    assert llm.available() and llm.name == "remote:Qwen" and llm.origin == "ai.lite.rent"
    monkeypatch.setenv("ALFA_LLM_API_KEY", "sk-from-environment")
    assert RemoteLLM().available()  # окружение важнее файла настроек


# --- выбор модели в фабрике ---


def test_factory_prefers_remote_then_ollama_then_rules(monkeypatch):
    monkeypatch.delenv("ALFA_LLM_API_KEY", raising=False)
    monkeypatch.delenv("ALFA_LLM", raising=False)
    monkeypatch.setattr(config, "_DOTENV", {})  # настоящий .env проекта в тест не вмешивается
    monkeypatch.setattr(factory.OllamaLLM, "available", lambda self: False)
    llm = factory.default_llm()
    assert isinstance(llm, factory.OfflineLLM) and "Нет ключа API" in llm.reason

    monkeypatch.setattr(factory.OllamaLLM, "available", lambda self: True)
    assert isinstance(factory.default_llm(), OllamaLLM)  # ключа нет — локальная модель

    monkeypatch.setattr(config, "_DOTENV", {"ALFA_LLM_API_KEY": "sk"})
    assert isinstance(factory.default_llm(), RemoteLLM)  # ключ появился — удалённая

    monkeypatch.setenv("ALFA_LLM", "ollama")
    assert isinstance(factory.default_llm(), OllamaLLM)  # выбор пользователя важнее наличия ключа
    monkeypatch.setattr(factory.OllamaLLM, "available", lambda self: False)
    assert isinstance(factory.default_llm(), factory.OfflineLLM) and "Ollama не запущена" in factory.default_llm().reason
