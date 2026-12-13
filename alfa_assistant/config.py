"""Общие настройки: где лежат данные, дата демо-снимка и внешние сервисы."""

from __future__ import annotations

import os
from datetime import date
from pathlib import Path

PACKAGE_DIR = Path(__file__).resolve().parent
ROOT = PACKAGE_DIR.parent

DATA_DIR = ROOT / "data"
PERSONA_DIR = DATA_DIR / "personas"
GENERATED_DIR = DATA_DIR / "generated"
STORES_DIR = GENERATED_DIR / "stores"
TARIFFS_FILE = DATA_DIR / "tariffs.json"
LOYALTY_FILE = DATA_DIR / "loyalty_programs.json"
LOGS_DIR = ROOT / "logs"

# Файл настроек рядом с проектом, в git не попадает (см. .gitignore). Порядок важности:
# переменная окружения → файл .env → значение по умолчанию в коде.
ENV_FILE = ROOT / ".env"
_DOTENV: dict[str, str] = {}


def reload_dotenv(path: Path | None = None) -> dict[str, str]:
    """Прочитать файл настроек «КЛЮЧ=ЗНАЧЕНИЕ»: строки с # — комментарии, кавычки вокруг значения снимаются.
    Читается при старте; путь нужен отдельный только в тестах."""
    _DOTENV.clear()
    try:
        lines = (path or ENV_FILE).read_text(encoding="utf-8").splitlines()
    except OSError:
        return _DOTENV  # файла нет — работают значения по умолчанию
    for line in lines:
        key, sep, value = line.partition("=")
        if sep:
            _DOTENV[key.split("#", 1)[0].strip()] = value.split("#", 1)[0].strip().strip("'\"")
    return _DOTENV


reload_dotenv()


def getenv(name: str, default: str = "") -> str:
    """Настройка по имени: переменная окружения, затем файл .env, затем default."""
    return os.environ.get(name, _DOTENV.get(name, default))

# Демо-данные — снимок на одну дату: операции за три месяца до неё, сроки акций, график выплат.
# Меняется только перегенерацией: ALFA_DEMO_DATE=ГГГГ-ММ-ДД alfa-gen-data
_DEFAULT_DEMO_DATE = date(2026, 12, 2)

# Seed генератора: при каждом запуске данные получаются одинаковые.
SEED = 20261202


def demo_date() -> date:
    raw = getenv("ALFA_DEMO_DATE")
    return date.fromisoformat(raw) if raw else _DEFAULT_DEMO_DATE


def bank_url() -> str:
    return getenv("ALFA_BANK_URL", "http://127.0.0.1:8000")


def ollama_host() -> str:
    return getenv("OLLAMA_HOST", "http://127.0.0.1:11434")


def ollama_model() -> str:
    return getenv("ALFA_MODEL", "qwen3:8b")


def llm_backend() -> str:
    """Какая модель отвечает: «remote» — сервер по API-ключу (по умолчанию), «ollama» — локальная."""
    return getenv("ALFA_LLM", "remote")


def llm_base_url() -> str:
    return getenv("ALFA_LLM_URL", "https://ai.lite.rent/llm/v1")


def llm_model() -> str:
    return getenv("ALFA_LLM_MODEL", "Qwen")


def llm_api_key() -> str:
    """Ключ удалённой модели: ALFA_LLM_API_KEY в окружении или в файле .env (в git не попадает)."""
    return getenv("ALFA_LLM_API_KEY").strip()


def ollama_context() -> int:
    """Контекст модели в токенах. Дефолт Ollama (4096) мал: инструкция с инструментами — это ≈1700 токенов,
    и на длинных результатах поиска Ollama молча выбрасывает начало диалога вместе с инструкцией."""
    return int(getenv("ALFA_NUM_CTX", 8192))


def default_persona() -> str:
    return getenv("ALFA_PERSONA", "")
