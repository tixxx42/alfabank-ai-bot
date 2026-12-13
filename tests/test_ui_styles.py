"""Стили интерфейса: правила, о которых AppTest ничего не знает — он не рисует разметку и не считает попадания кликов."""

from __future__ import annotations

import re

from alfa_assistant.ui.style import DS_DIR

CSS = (DS_DIR / "streamlit.css").read_text(encoding="utf-8")
SEND_ROW = '.stApp [data-testid="stChatInput"] > div > div > div:last-child'
TEXTAREA = '.stApp [data-testid="stChatInputTextArea"]'


def declarations(selector: str) -> dict[str, str]:
    """Объявления правил с таким селектором вне @media: имя свойства → значение, у одинаковых имён побеждает позднее."""
    css = re.sub(r"/\*.*?\*/", "", CSS, flags=re.S)
    css = re.sub(r"@media[^{]*\{(?:[^{}]*\{[^{}]*\})*[^{}]*\}", "", css)  # вложенные блоки — отдельная история
    found: dict[str, str] = {}
    for match in re.finditer(r"([^{}]+)\{([^{}]*)\}", css):
        if match.group(1).strip() != selector:
            continue
        for item in match.group(2).split(";"):
            if ":" in item:
                name, value = item.split(":", 1)
                found[name.strip()] = value.strip()
    return found


def test_send_button_row_does_not_cover_the_input():
    """Строка с кнопкой отправки лежит поверх поля: накрыв всё поле, она перехватывала клики — курсор ставился только по краям."""
    row = declarations(SEND_ROW)
    assert row.get("position") == "absolute" and row.get("pointer-events") == "none"
    assert declarations(SEND_ROW + " > *").get("pointer-events") == "none"
    assert declarations(SEND_ROW + " button").get("pointer-events") == "auto"  # сама кнопка кликабельна


def test_input_height_is_left_to_streamlit():
    """Streamlit сам увеличивает поле под длинный текст; фиксированная высота прятала лишние строки в прокрутку."""
    textarea = declarations(TEXTAREA)
    assert textarea.get("min-height") == "var(--size-m-height)" and "height" not in textarea
