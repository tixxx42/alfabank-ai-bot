"""Оформление демо по дизайн-системе Альфа-Банка: подключение токенов и вывод текста ролями дизайн-системы.

Источники — репозиторий знаний ds-ai-hub: core/web/tokens (значения из @alfalab/core-components-vars),
core/web/tokens/typography (Alfa Interface Sans), core/common/tokens (правила выбора), core/common/editorial-policy.
"""

from __future__ import annotations

from html import escape
from pathlib import Path

import streamlit as st

from ..editorial import NBSP, typograph

DS_DIR = Path(__file__).with_name("ds")


def load_styles() -> None:
    """Токены, типографика и стили элементов — один <style> на перерисовку."""
    css = "\n".join((DS_DIR / name).read_text(encoding="utf-8") for name in ("tokens.css", "typography.css", "streamlit.css"))
    st.html(f"<style>{css}</style>")


def text(role: str, value: str, *, html: bool = False) -> None:
    """Текст в типографской роли. role — классы после «ds-»: «caption», «headline-small», «title headline-small»."""
    body = value if html else escape(typograph(value))
    classes = " ".join(f"ds-{name}" for name in role.split())
    st.html(f'<div class="{classes}">{body}</div>')


def code(value: str) -> str:
    return f"<code>{escape(value)}</code>"


def badge(tone: str, label: str) -> None:
    """Статус по StatusBadge: круг цвета статуса (positive / attention / negative) и подпись."""
    glyph = {"positive": "✓", "attention": "!", "negative": "×"}.get(tone, "•")
    st.html(f'<div class="ds-badge" data-tone="{tone}"><i>{glyph}</i>{escape(typograph(label))}</div>')


def note(tone: str, body: str) -> None:
    """Плашка-уведомление на приглушённом статусном фоне. body — доверенная разметка (собирай через escape и code)."""
    st.html(f'<div class="ds-note" data-tone="{tone}">{body}</div>')


def secs(seconds: float) -> str:
    """Время по редполитике: запятая в дроби, число не отрывается от единицы — «0,01 с»."""
    return f"{seconds:.2f}".replace(".", ",") + f"{NBSP}с"


def plural(count: int, one: str, few: str, many: str) -> str:
    last, tail = count % 10, count % 100
    word = one if last == 1 and tail != 11 else few if 1 < last < 5 and not 11 < tail < 15 else many
    return f"{count}{NBSP}{word}"
