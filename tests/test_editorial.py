"""Редполитика дизайн-системы банка (ds-ai-hub: core/common/editorial-policy) — доводка текста ответа."""

import pytest

from alfa_assistant.editorial import MINUS, NBSP, NB_HYPHEN, NNBSP, typograph
from alfa_assistant.formatting import fmt_rub


@pytest.mark.parametrize("text, expected", [
    # длинное тире прибито неразрывным пробелом к предыдущему слову; дефис и среднее тире в роли тире — тоже длинное
    ("Дешевле всего — Самокат", f"Дешевле всего{NBSP}— Самокат"),
    ("Дешевле всего - Самокат", f"Дешевле всего{NBSP}— Самокат"),
    ("Дешевле всего – Самокат", f"Дешевле всего{NBSP}— Самокат"),
    # интервал: среднее тире с узким неразрывным пробелом с обеих сторон
    ("Доставка 15–30 минут", f"Доставка 15{NNBSP}–{NNBSP}30 минут"),
    ("Доставка 15 – 30 минут", f"Доставка 15{NNBSP}–{NNBSP}30 минут"),
    ("траты за октябрь – ноябрь", f"траты за{NBSP}октябрь{NNBSP}–{NNBSP}ноябрь"),
    # предлоги, союзы и местоимения переносятся вместе со следующим словом
    ("Кэшбэк в кафе и ресторанах", f"Кэшбэк в{NBSP}кафе и{NBSP}ресторанах"),
    ("до 10% годовых", f"до{NBSP}10% годовых"),
    ("С подпиской вы получаете больше", f"С{NBSP}подпиской вы{NBSP}получаете больше"),
    ("Альфа-Карта: вернётся 600 ₽", f"Альфа{NB_HYPHEN}Карта: вернётся 600 ₽"),  # слово с дефисом не рвётся
    ("Т-Банк, 54-ФЗ, онлайн-касса", f"Т{NB_HYPHEN}Банк, 54-ФЗ, онлайн{NB_HYPHEN}касса"),  # цифра перед дефисом — не слово
    ("Кэшбэк 5 % в категориях", f"Кэшбэк 5% в{NBSP}категориях"),  # знак процента слитно с цифрой
    ("начислят 7 декабря 2026", f"начислят 7{NBSP}декабря 2026"),  # число не отрывается от месяца
    ("начислят 7 декабря 2026 года", f"начислят 7{NBSP}декабря 2026"),  # дата словами — без слова «года»
    ("Для января 2027 года выберите", "Для января 2027 выберите"),
])
def test_typograph(text, expected):
    assert typograph(text) == expected


def test_typograph_keeps_untouched_what_must_not_change():
    number = f"1{NNBSP}244{NNBSP}₽"  # уже готовые суммы не меняются
    assert typograph(f"Итого {number}") == f"Итого {number}"
    assert typograph(f"Выгода {number} — {number}") == f"Выгода {number}{NBSP}— {number}"
    assert typograph("– Кафе\n– Такси") == "– Кафе\n– Такси"  # маркер списка в начале строки — не интервал
    assert typograph("2027-01-05, 000-12-34, milk_32_1l") == "2027-01-05, 000-12-34, milk_32_1l"  # даты, телефоны, ключи
    assert typograph(f"масло – {fmt_rub(500)}") == f"масло{NBSP}— {fmt_rub(500)}"  # «масло» — не месяц: это тире, а не интервал
    assert typograph("Java-скрипт и 3,2%") == f"Java{NB_HYPHEN}скрипт и{NBSP}3,2%"
    assert typograph("") == ""
    assert typograph(fmt_rub(-125000)) == f"{MINUS}1{NNBSP}250{NNBSP}₽"  # минус слитно с числом


def test_numbers_survive_typograph_for_verification():
    from alfa_assistant.agent.verify import numbers_in

    raw = "Итого 1 244,50 ₽, кэшбэк 5 %, доставка 15–30 минут, экономия 2 400 ₽"
    assert numbers_in(typograph(raw)) == numbers_in(raw) == ["1244.5", "5", "15", "30", "2400"]


def test_bank_symbols_are_the_ones_from_the_editorial_policy():
    assert (NBSP, NNBSP, NB_HYPHEN, MINUS) == ("\u00a0", "\u202f", "\u2011", "\u2212")
