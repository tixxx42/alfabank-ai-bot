"""alfa-demo: одна команда на всё демо — подготовить данные, поднять мок API Альфы, открыть чат."""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import threading
import time
import webbrowser
from pathlib import Path

import httpx

from .. import config
from ..agent.factory import default_llm
from ..generator.catalogs import load_or_generate_stores
from ..generator.operations import load_or_generate
from ..generator.personas import PERSONAS
from ..profiles import default_persona

APP = Path(__file__).with_name("app.py")
BANK_START_TIMEOUT = 30.0
CHAT_START_TIMEOUT = 30.0


def bank_alive(url: str) -> bool:
    try:
        return httpx.get(f"{url}/health", timeout=1.5).is_success
    except httpx.HTTPError:
        return False


def chat_alive(port: int) -> bool:
    try:
        return httpx.get(f"http://127.0.0.1:{port}/_stcore/health", timeout=1.0).is_success
    except httpx.HTTPError:
        return False


def open_browser(port: int, url: str) -> None:
    """Открыть чат в браузере по умолчанию, когда Streamlit поднимется."""
    for _ in range(int(CHAT_START_TIMEOUT * 10)):
        if chat_alive(port):
            break
        time.sleep(0.1)
    webbrowser.open(url)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Запустить демо: мок API Альфы + чат с ассистентом")
    parser.add_argument("--port", type=int, default=8501, help="Порт чата Streamlit")
    parser.add_argument("--no-browser", action="store_true", help="Не открывать браузер")
    args = parser.parse_args(argv)

    print("Готовлю демо-данные (генерируются один раз, дальше читаются из data/generated)…")
    for spec in PERSONAS:
        load_or_generate(spec.id)
    load_or_generate_stores()

    url = config.bank_url().rstrip("/")
    bank = None
    if bank_alive(url):
        print(f"Мок API Альфы уже запущен: {url}")
    else:
        bank = subprocess.Popen([sys.executable, "-m", "alfa_assistant.mock_alfa"])  # до выхода из демо
        for _ in range(int(BANK_START_TIMEOUT * 10)):
            if bank_alive(url):
                break
            time.sleep(0.1)
        else:
            print(f"! Мок API Альфы не ответил за {BANK_START_TIMEOUT:.0f} с на {url} — инструменты банка будут выдавать ошибку")
        print(f"Мок API Альфы запущен: {url}/health")

    llm = default_llm()
    if llm.available():
        where = getattr(llm, "origin", "") or getattr(llm, "host", "")
        print(f"Модель: {llm.name}" + (f" ({where})" if where else ""))
    else:
        print(f"Модель не подключена: {llm.reason}")
        print(f"   Чтобы включить LLM: ключ в файле .env рядом с проектом (ALFA_LLM_API_KEY=…) или локальная Ollama (brew install ollama && ollama pull {config.ollama_model()})")

    env = {**os.environ, "ALFA_PERSONA": config.getenv("ALFA_PERSONA", default_persona())}
    chat_url = f"http://localhost:{args.port}"
    print(f"Чат: {chat_url}  (персона по умолчанию: {env['ALFA_PERSONA']}). Выход — Ctrl+C.\n", flush=True)
    if not args.no_browser:
        threading.Thread(target=open_browser, args=(args.port, chat_url), daemon=True).start()  # Streamlit пока поднимается
    stopped = False
    try:
        # headless: без вопросов про e-mail при первом запуске; браузер открывает лаунчер сам
        subprocess.run(
            [sys.executable, "-m", "streamlit", "run", str(APP), "--server.port", str(args.port), "--server.headless", "true",
             "--browser.gatherUsageStats", "false", "--client.toolbarMode", "minimal", "--theme.primaryColor", "#EF3124"],
            env=env, check=False,
        )
    except KeyboardInterrupt:  # Ctrl+C в терминале получает вся группа процессов: чат останавливается вместе с лаунчером
        stopped = True
    finally:
        if bank is not None:  # мок банка живёт только пока открыто демо
            bank.terminate()
            try:
                bank.wait(timeout=10)
            except subprocess.TimeoutExpired:
                bank.kill()
    if stopped:
        print("\nДемо остановлено.")


if __name__ == "__main__":
    main()
