"""alfa-demo: одна команда поднимает всё демо и не задаёт вопросов в терминале."""

from __future__ import annotations

import sys
from types import SimpleNamespace

import pytest

from alfa_assistant.ui import launch

APP = str(launch.APP)


def flag(command: list[str], name: str) -> str:
    return command[command.index(name) + 1]


class FakeBank:
    """Подставной процесс мока банка: помнит команду и что его остановили."""

    def __init__(self, args, **kwargs):
        self.args = args
        self.terminated = False

    def terminate(self):
        self.terminated = True

    def wait(self, timeout=None):
        return 0


@pytest.fixture
def runner(monkeypatch):
    """Запуск лаунчера без настоящих процессов: Streamlit «работает» мгновенно, браузер не открывается."""
    state = SimpleNamespace(streamlit=None, env=None, banks=[], opened=[], subprocess=None)
    fake_subprocess = SimpleNamespace(
        Popen=lambda args, **kwargs: state.banks.append(FakeBank(args, **kwargs)) or state.banks[-1],
        run=lambda cmd, env, check: setattr(state, "streamlit", cmd) or setattr(state, "env", env),
    )
    state.subprocess = fake_subprocess
    offline = SimpleNamespace(available=lambda: False, name="offline", reason="Нет ключа API и Ollama не запущена.")
    monkeypatch.setattr(launch, "subprocess", fake_subprocess)
    monkeypatch.setattr(launch, "default_llm", lambda model=None: offline)
    monkeypatch.setattr(launch, "load_or_generate", lambda persona_id: None)
    monkeypatch.setattr(launch, "load_or_generate_stores", lambda: None)
    monkeypatch.setattr(launch, "BANK_START_TIMEOUT", 0.2)
    monkeypatch.setattr(launch, "open_browser", lambda port, url: state.opened.append(url))
    return state


@pytest.mark.parametrize("bank_up", [False, True])
def test_launcher_starts_bank_chat_and_browser(runner, monkeypatch, capsys, bank_up):
    monkeypatch.setattr(launch, "bank_alive", lambda url: bank_up)
    launch.main(["--port", "8599"])

    if bank_up:  # мок уже поднят раньше — второй не нужен
        assert runner.banks == []
    else:
        assert runner.banks[0].args[1:] == ["-m", "alfa_assistant.mock_alfa"]
        assert runner.banks[0].terminated  # мок банка останавливается вместе с чатом
    assert runner.opened == ["http://localhost:8599"]  # браузер открывает сам лаунчер
    assert runner.env["ALFA_PERSONA"] == "student"

    command = runner.streamlit
    assert command[:5] == [sys.executable, "-m", "streamlit", "run", APP]
    assert flag(command, "--server.port") == "8599" and flag(command, "--client.toolbarMode") == "minimal"
    assert flag(command, "--browser.gatherUsageStats") == "false"
    assert flag(command, "--server.headless") == "true"  # иначе при первом запуске Streamlit спрашивает e-mail и ждёт ввода
    output = capsys.readouterr().out
    assert "Чат: http://localhost:8599" in output and "Модель не подключена" in output and "Мок API Альфы" in output


def test_launcher_prints_the_model_origin(runner, monkeypatch, capsys):
    """Когда модель есть, лаунчер показывает её имя и адрес сервера — пользователь видит, кто отвечает."""
    monkeypatch.setattr(launch, "bank_alive", lambda url: True)
    monkeypatch.setattr(launch, "default_llm", lambda model=None: SimpleNamespace(available=lambda: True, name="remote:Qwen", origin="ai.lite.rent"))
    launch.main(["--port", "8596", "--no-browser"])
    assert "Модель: remote:Qwen (ai.lite.rent)" in capsys.readouterr().out


def test_launcher_without_browser(runner, monkeypatch, capsys):
    monkeypatch.setattr(launch, "bank_alive", lambda url: True)
    launch.main(["--port", "8598", "--no-browser"])
    assert runner.opened == [] and runner.streamlit is not None
    assert "Чат: http://localhost:8598" in capsys.readouterr().out


def test_launcher_stops_cleanly_on_ctrl_c(runner, monkeypatch, capsys):
    """Ctrl+C в терминале — штатная остановка: без трейсбека, мок банка остановлен."""

    def interrupted(cmd, env, check):
        raise KeyboardInterrupt

    monkeypatch.setattr(launch, "bank_alive", lambda url: False)
    monkeypatch.setattr(runner.subprocess, "run", interrupted)
    launch.main(["--port", "8597", "--no-browser"])
    assert runner.banks[0].terminated
    assert "Демо остановлено." in capsys.readouterr().out


def test_open_browser_waits_for_chat(monkeypatch):
    polls = SimpleNamespace(count=0, opened=[])

    def chat_alive(port):
        polls.count += 1
        return polls.count >= 3  # чат поднимается не сразу

    monkeypatch.setattr(launch, "chat_alive", chat_alive)
    monkeypatch.setattr(launch.webbrowser, "open", lambda url: polls.opened.append(url))
    launch.open_browser(8501, "http://localhost:8501")
    assert polls.opened == ["http://localhost:8501"] and polls.count == 3  # открыли, только когда чат ответил
