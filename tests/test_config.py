"""Файл настроек .env: разбор «КЛЮЧ=ЗНАЧЕНИЕ» и приоритет «окружение → файл → значение по умолчанию»."""

from __future__ import annotations

import pytest

from alfa_assistant import config


@pytest.fixture
def env_file(tmp_path, monkeypatch):
    """Отдельный файл настроек: настоящий .env проекта на время теста не участвует."""
    path = tmp_path / "env"
    monkeypatch.setattr(config, "ENV_FILE", path)
    config.reload_dotenv(path)
    yield path
    config.reload_dotenv()  # вернуть настройки проекта


def test_dotenv_is_parsed(env_file):
    env_file.write_text(
        "# комментарий целиком\n"
        "ALFA_LLM_API_KEY = 'sk-secret'   # ключ модели\n"
        'ALFA_LLM_MODEL="Qwen"\n'
        "ALFA_PERSONA=pensioner\n"
        "мусор без знака равенства\n",
        encoding="utf-8",
    )
    assert config.reload_dotenv(env_file) == {
        "ALFA_LLM_API_KEY": "sk-secret",  # кавычки сняты, комментарий отрезан
        "ALFA_LLM_MODEL": "Qwen",
        "ALFA_PERSONA": "pensioner",
    }


def test_env_file_beats_defaults_and_environment_beats_file(env_file, monkeypatch):
    env_file.write_text("ALFA_PERSONA=couple\n", encoding="utf-8")
    config.reload_dotenv(env_file)
    assert config.default_persona() == "couple"
    monkeypatch.setenv("ALFA_PERSONA", "student")
    assert config.default_persona() == "student"  # переменная окружения важнее файла


def test_missing_file_means_defaults(env_file, monkeypatch):
    monkeypatch.delenv("ALFA_PERSONA", raising=False)
    assert config.default_persona() == ""  # файла нет — значение по умолчанию из кода
    assert config.llm_api_key() == ""
