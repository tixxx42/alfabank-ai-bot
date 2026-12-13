"""Приложение Streamlit целиком — через AppTest: тот же код, что крутится в браузере, но без браузера."""

from __future__ import annotations

import json
from types import SimpleNamespace

from fastapi.testclient import TestClient
from streamlit.testing.v1 import AppTest

from alfa_assistant import config
from alfa_assistant.agent import factory
from alfa_assistant.agent.agent import ToolCall
from alfa_assistant.agent.bank import BankClient
from alfa_assistant.agent.factory import OfflineLLM
from alfa_assistant.agent.llm import FakeLLM, tool_call
from alfa_assistant.editorial import NBSP, NB_HYPHEN, NNBSP
from alfa_assistant.stores import client as store_client
from alfa_assistant.ui import style

APP = config.PACKAGE_DIR / "ui" / "app.py"


def app_with(mock_app, hub, tmp_path, monkeypatch, llm) -> AppTest:
    """Приложение с моком банка в памяти, общим подключением к магазинам и заданной моделью."""
    monkeypatch.setattr(config, "LOGS_DIR", tmp_path / "logs")
    monkeypatch.setattr(config, "ROOT", tmp_path)  # подпись с путём журнала в сайдбаре
    monkeypatch.setattr(factory, "BankClient", lambda persona_id: BankClient(persona_id=persona_id, client=TestClient(mock_app, base_url="http://mock")))
    monkeypatch.setattr(store_client, "StoreHub", lambda *args, **kwargs: hub)
    monkeypatch.setattr(factory, "default_llm", lambda model=None: llm)
    return AppTest.from_file(str(APP), default_timeout=60)


def marked(block, role: str) -> list[str]:
    """Разметка элементов дизайн-системы заданной роли — например, статусы (class="ds-badge…")."""
    return [el.value for el in block.html if f'class="ds-{role}' in el.value]


def examples(at) -> list[str]:
    return [button.label for button in at.button if button.key and button.key.startswith("example-")]


def questions(at) -> list[str]:
    """Тексты исходящих сообщений — серые пузыри: контейнеры с ключом outgoing-<персона>-<номер>."""
    return [block.markdown[0].value for block in at.main.container if (block.key or "").startswith("outgoing-")]


def test_rules_mode_from_example_to_answer(mock_app, hub, tmp_path, monkeypatch):
    at = app_with(mock_app, hub, tmp_path, monkeypatch, OfflineLLM("тест без модели")).run()
    assert not at.exception
    assert at.sidebar.selectbox[0].value == "student" and len(at.chat_message) == 0
    assert marked(at.sidebar, "title") == ['<div class="ds-title ds-headline-xsmall"><span class="ds-logo"></span>Альфа-ассистент</div>']
    assert marked(at.main, "title") == [f'<div class="ds-title ds-headline-small">Помогу с{NBSP}покупками и{NBSP}платежами</div>']  # заголовок без точки
    assert examples(at)[:2] == ["Корзина с доставкой", "Завтрак на неделю"] and f"Перевод 30{NNBSP}000{NNBSP}₽" in examples(at)

    at.button[0].click().run()  # пример «Корзина с доставкой» — запрос из раздела 8 ТЗ
    assert not at.exception
    [question], answer = questions(at), at.chat_message[0]
    assert question == "Хочу купить молоко, хлеб, яйца и колу — где выгоднее с доставкой сегодня?"
    assert answer.markdown[0].value.startswith(f"Дешевле всего{NBSP}— Самокат с{NBSP}доставкой: 562,60{NNBSP}₽")
    assert answer.button[0].label == f"Открыть корзину в{NBSP}Самокате"
    trace, tool = answer.expander
    assert trace.label.startswith(f"Как получен ответ: правила и шаблон — модель не помогла, 1{NBSP}инструмент, 0,")
    assert tool.label.startswith("1. compare_basket_prices — готово, 0,")
    assert marked(trace, "badge")[0] == f'<div class="ds-badge" data-tone="positive"><i>✓</i>Все числа и{NBSP}даты в{NBSP}ответе совпадают с{NBSP}результатами инструментов</div>'
    assert marked(trace, "badge")[1] == f'<div class="ds-badge" data-tone="attention"><i>!</i>тест без{NBSP}модели</div>'  # почему не модель
    assert marked(tool, "caption")[0].startswith('<div class="ds-caption">Аргументы: {&quot;items&quot;: [&quot;milk_32_1l&quot;')
    assert '"store": "samokat"' in tool.code[0].value  # каждое число ответа можно найти в результате инструмента
    assert examples(at) == []  # после первого вопроса примеры уступают место диалогу

    answer.button[0].click().run()  # заглушка: заказ в MVP не оформляется
    assert marked(at.chat_message[-1].container[0], "note")[0] == (
        f'<div class="ds-note" data-tone="info">В MVP заказ не оформляется — оплату делает приложение магазина. Корзина собрана, итог с доставкой: 562,60{NNBSP}₽</div>'
    )
    log = next((tmp_path / "logs").glob("dialogs-*.jsonl"))  # файл журнала называется по сегодняшней дате, а не по дате снимка
    record = json.loads(log.read_text(encoding="utf-8").strip().splitlines()[-1])
    assert record["source"] == "rules" and record["question"] == question  # журнал диалога ведётся


def test_persona_switch_keeps_dialogs_apart(mock_app, hub, tmp_path, monkeypatch):
    at = app_with(mock_app, hub, tmp_path, monkeypatch, OfflineLLM("тест")).run()
    at.chat_input[0].set_value("Покупаю телевизор за 60 000 ₽ — какой картой платить?").run()
    assert f"картой Альфа{NB_HYPHEN}Карта: вернётся 600{NNBSP}₽ (1%)" in at.chat_message[-1].markdown[0].value  # без кавычек вокруг названия карты

    at.sidebar.selectbox[0].select("multibank").run()
    assert not at.exception and len(at.chat_message) == 0 and len(examples(at)) == 10  # у другой персоны свой диалог
    at.chat_input[0].set_value("Покупаю телевизор за 60 000 ₽ — какой картой платить?").run()
    assert f"платите картой Дебетовая T{NB_HYPHEN}Банка (Т{NB_HYPHEN}Банк): вернётся 3{NNBSP}000{NNBSP}₽ (5%)." in at.chat_message[-1].markdown[0].value

    at.sidebar.selectbox[0].select("student").run()
    assert len(questions(at)) == 1 and "Альфа‑Карта" in at.chat_message[-1].markdown[0].value  # диалог первой персоны на месте
    assert at.sidebar.button[0].label == "Начать диалог заново"
    at.sidebar.button[0].click().run()
    assert len(questions(at)) == 0 and len(at.chat_message) == 0 and at.sidebar.button[0].disabled


def test_model_answer_is_shown_when_numbers_are_confirmed(mock_app, hub, tmp_path, monkeypatch):
    llm = FakeLLM([tool_call("cashback_summary", {}), {"role": "assistant", "content": "$template"}])
    at = app_with(mock_app, hub, tmp_path, monkeypatch, llm).run()
    assert any(value.startswith('<div class="ds-badge" data-tone="positive"><i>✓</i>Модель: fake</div>') for value in marked(at.sidebar, "badge"))
    at.chat_input[0].set_value("Сколько кэшбэка накопилось?").run()
    assert not at.exception and len(llm.calls) == 2
    answer = at.chat_message[-1]
    assert answer.expander[0].label.startswith(f"Как получен ответ: ответ модели, 1{NBSP}инструмент, ")
    assert answer.markdown[0].value.startswith(f"Кэшбэка накоплено: 2{NNBSP}313,62")


def test_invented_number_is_replaced_by_template(mock_app, hub, tmp_path, monkeypatch):
    llm = FakeLLM([tool_call("check_fee", {"amount_rub": 30000, "operation": "transfer"}), {"role": "assistant", "content": "$template+wrong"}])
    at = app_with(mock_app, hub, tmp_path, monkeypatch, llm).run()
    at.chat_input[0].set_value("перевести 30 000").run()
    answer = at.chat_message[-1]
    assert "999" not in answer.markdown[0].value and f"585{NNBSP}₽" in answer.markdown[0].value
    trace = answer.expander[0]
    assert trace.label.startswith("Как получен ответ: шаблон по результатам инструментов, ")
    note = marked(trace, "note")[0]
    assert note.startswith('<div class="ds-note" data-tone="attention">Модель назвала числа, которых нет в результатах инструментов (999), — показан ответ по шаблону. Ответ модели:<p class="ds-note-raw">')
    assert note.endswith("999 ₽.</p></div>")  # что именно придумала модель


def test_informal_answer_is_replaced_by_template(mock_app, hub, tmp_path, monkeypatch):
    """Числа верные, но модель обратилась к клиенту на «ты» — показан шаблон, а в раскрытии сказано, почему."""
    llm = FakeLLM([tool_call("cashback_summary", {}), {"role": "assistant", "content": "Кэшбэка накоплено: 2 313,62 ₽. Проверь в приложении."}])
    at = app_with(mock_app, hub, tmp_path, monkeypatch, llm).run()
    at.chat_input[0].set_value("Сколько кэшбэка накопилось?").run()
    assert not at.exception
    trace = at.chat_message[-1].expander[0]
    assert trace.label.startswith("Как получен ответ: шаблон по результатам инструментов, ")
    note = marked(trace, "note")[0]
    assert note.startswith('<div class="ds-note" data-tone="attention">Модель обратилась к вам на «ты» («проверь») — показан ответ по шаблону. Ответ модели:')


def test_live_progress_lines():
    """Пока модель думает, индикатор показывает каждый шаг: обращение к модели и результат инструмента."""
    from alfa_assistant.ui import app  # модуль импортируется без запуска приложения: main() под __main__

    status = SimpleNamespace(lines=[], markdown=lambda line, unsafe_allow_html: status.lines.append(line))
    progress = app.progress_writer(status)
    progress({"type": "model"})
    progress({"type": "tool", "call": ToolCall("check_fee", {"amount_rub": 30000}, True, "{}", 0.5)})
    progress({"type": "tool", "call": ToolCall("nope", {}, False, '{"error": "..."}', 0.01)})
    assert status.lines == [
        '<div class="ds-step">Спрашиваю модель</div>',
        f'<div class="ds-step">Инструмент <code>check_fee</code> с аргументами <code>{{"amount_rub": 30000}}</code> — готово, 0,50{NBSP}с</div>',
        f'<div class="ds-step">Инструмент <code>nope</code> с аргументами <code>{{}}</code> — ошибка, 0,01{NBSP}с</div>',
    ]


def test_design_system_helpers():
    assert style.code("a<b") == "<code>a&lt;b</code>"
    assert style.secs(0.5) == f"0,50{NBSP}с"  # запятая в дроби, единица не отрывается от числа
    words = ("инструмент", "инструмента", "инструментов")
    assert [style.plural(number, *words) for number in (1, 2, 5, 11, 21)] == [f"1{NBSP}инструмент", f"2{NBSP}инструмента", f"5{NBSP}инструментов", f"11{NBSP}инструментов", f"21{NBSP}инструмент"]
