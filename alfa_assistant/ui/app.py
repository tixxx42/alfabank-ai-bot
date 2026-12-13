"""Демо-чат Streamlit в дизайн-системе Альфа-Банка: выбор персоны, диалог с ассистентом, ход выполнения.

Оформление — ui/style.py и ui/ds/*.css (токены, типографика, стили). Запускать через `alfa-demo`
(поднимает мок API Альфы) или напрямую: streamlit run alfa_assistant/ui/app.py
"""

from __future__ import annotations

import json
from html import escape

import httpx
import streamlit as st

from alfa_assistant import config
from alfa_assistant.agent.eval import TEST_QUERIES
from alfa_assistant.agent.factory import create_agent
from alfa_assistant.editorial import typograph
from alfa_assistant.profiles import default_persona, list_personas
from alfa_assistant.stores.client import StoreHub
from alfa_assistant.ui.style import badge, code, load_styles, note, plural, secs, text

SOURCE_LABEL = {
    "llm": "ответ модели",
    "template": "шаблон по результатам инструментов",
    "rules": "правила и шаблон — модель не помогла",
}
EXAMPLES = [  # подпись на кнопке для запросов из раздела 8 ТЗ
    "Корзина с доставкой", "Завтрак на неделю", "Категории на январь", "Кэшбэк и выплаты", "Карта для телевизора",
    "Пятёрочка", "Перевод 30\u202f000\u202f₽", "Снятие наличных", "Товара нет нигде", "Вопрос не по теме",
]
HISTORY_TURNS = 3  # сколько прошлых реплик помнить в диалоге

st.set_page_config(page_title="Альфа-ассистент · демо", page_icon="🔴", layout="centered")


@st.cache_resource
def store_hub() -> StoreHub:
    """Одно подключение к MCP-серверам магазинов на процесс — живёт между перерисовками и общее для всех сессий."""
    hub = StoreHub()
    hub.start()
    return hub


def get_agent(persona_id: str):
    """Агент с профилем карт и историей операций персоны — свой на сессию браузера, общий только на смены персоны."""
    agents = st.session_state.setdefault("agents", {})
    if persona_id not in agents:
        agents[persona_id] = create_agent(persona_id=persona_id, hub=store_hub())
    return agents[persona_id]


@st.cache_resource(ttl=10)
def bank_status() -> bool:
    try:
        return httpx.get(f"{config.bank_url()}/health", timeout=1.5).is_success
    except httpx.HTTPError:
        return False


def md(text_value: str) -> str:
    """Markdown с жёсткими переносами строк: шаблоны пишут каждую мысль с новой строки."""
    return "  \n".join(text_value.split("\n"))


def show_trace(turn, key: str) -> None:
    """Откуда взялся ответ: проверка чисел и результаты инструментов — каждое число ответа можно найти здесь."""
    with st.expander(f"Как получен ответ: {SOURCE_LABEL.get(turn.source, turn.source)}, {plural(len(turn.calls), 'инструмент', 'инструмента', 'инструментов')}, {secs(turn.seconds)}", key=f"trace-{key}"):
        if turn.verified:
            badge("positive", "Все числа и даты в ответе совпадают с результатами инструментов")
        else:
            badge("negative", "Числа без подтверждения: " + ", ".join(turn.unknown_numbers))
        if turn.error:
            badge("attention", turn.error)
        if turn.raw_answer:
            rejected = ", ".join(turn.rejected_numbers)
            why = (
                f"Модель назвала числа, которых нет в результатах инструментов ({rejected}), — показан ответ по шаблону."
                if rejected else "Модель ответила без инструментов, по общим соображениям, — показан ответ по результатам инструментов."
            )
            if turn.rejected_reason:
                why = f"Модель {turn.rejected_reason} — показан ответ по шаблону."
            note("attention", escape(f"{why} Ответ модели:") + f'<p class="ds-note-raw">{escape(turn.raw_answer)}</p>')
    for number, call in enumerate(turn.calls, start=1):
        state = "готово" if call.ok else "ошибка"
        with st.expander(f"{number}. {call.name} — {state}, {secs(call.seconds)}", key=f"call-{key}-{number}"):
            text("caption", f"Аргументы: {json.dumps(call.arguments, ensure_ascii=False)}")
            try:
                pretty = json.dumps(json.loads(call.payload), ensure_ascii=False, indent=1)
            except ValueError:
                pretty = call.payload
            st.code(pretty[:6000] + ("\n…" if len(pretty) > 6000 else ""), language="json")


def answer_actions(turn, key: str) -> None:
    for number, action in enumerate(turn.actions()):
        # Заглушка: в MVP заказ и оплата остаются в приложении магазина
        if st.button(typograph(action["label"]), type="primary", key=f"action-{key}-{number}"):
            note("info", escape(f"В MVP заказ не оформляется — оплату делает приложение магазина. Корзина собрана, итог с доставкой: {action['total']}"))


def show_turn(turn, key: str) -> None:
    """Входящее сообщение: пузырь с ответом и кнопками, под ним — раскрытия с расчётом."""
    with st.container(key=f"bubble-{key}"):
        st.markdown(md(turn.answer))
        answer_actions(turn, key)
    show_trace(turn, key)


def show_question(question: str, key: str) -> None:
    """Исходящее сообщение — серый пузырь справа, без аватара."""
    with st.container(key=f"outgoing-{key}"):
        st.markdown(question)


def progress_writer(status):
    """Колбэк хода выполнения для Agent.on_event: пишет в индикатор, пока модель думает."""
    def progress(event: dict) -> None:
        if event["type"] == "model":
            status.markdown('<div class="ds-step">Спрашиваю модель</div>', unsafe_allow_html=True)
        else:
            call = event["call"]
            arguments = json.dumps(call.arguments, ensure_ascii=False)
            status.markdown(
                f'<div class="ds-step">Инструмент <code>{call.name}</code> с аргументами <code>{arguments}</code> — '
                f"{'готово' if call.ok else 'ошибка'}, {secs(call.seconds)}</div>",
                unsafe_allow_html=True,
            )
    return progress


def ask(agent, question: str) -> None:
    """Задаёт вопрос и сразу показывает ответ; пока модель думает, идёт живой ход выполнения."""
    persona_id = agent.bank.persona_id
    dialog = st.session_state.dialogs[persona_id]
    history = [message for text_value, turn in dialog[-HISTORY_TURNS:] for message in ({"role": "user", "content": text_value}, {"role": "assistant", "content": turn.answer})]
    key = f"{persona_id}-{len(dialog)}"
    show_question(question, key)
    with st.chat_message("assistant"):
        with st.container(key=f"bubble-{key}"):
            status = st.status("Готовлю ответ", expanded=True)
            agent.on_event = progress_writer(status)
            try:
                turn = agent.run(question, history)
            finally:
                agent.on_event = None
            status.update(label="Готово", state="complete", expanded=False)
            st.markdown(md(turn.answer))
            answer_actions(turn, key)
        show_trace(turn, key)
    dialog.append((question, turn))


def main() -> None:
    load_styles()
    personas = {p["id"]: p for p in list_personas()}
    st.session_state.setdefault("dialogs", {})

    with st.sidebar:
        st.html('<div class="ds-title ds-headline-xsmall"><span class="ds-logo"></span>Альфа-ассистент</div>')
        text("caption", "Демо на вымышленных данных: реальные интеграции не используются, ничего не заказывается и не оплачивается")
        persona_id = st.selectbox(
            "Персона демо-данных", list(personas), index=list(personas).index(default_persona()),
            format_func=lambda pid: personas[pid]["title"], key="persona",
        )
        text("caption", personas[persona_id]["description"].rstrip("."))
        st.divider()
        agent = get_agent(persona_id)
        if agent.llm.available():
            origin = getattr(agent.llm, "origin", "")
            badge("positive", f"Модель: {getattr(agent.llm, 'model', agent.llm.name)}" + (f" ({origin})" if origin else ""))
        else:
            badge("attention", "Без модели — отвечаю по правилам и шаблонам")
            text("caption", f"Чтобы включить модель: в файле {code('.env')} задайте {code('ALFA_LLM_API_KEY=…')} или поставьте локальную Ollama ({code('ollama pull ' + config.ollama_model())})", html=True)
        bank = bank_status()
        badge("positive" if bank else "negative", "Мок API Альфы запущен" if bank else "Мок API Альфы не запущен — запустите alfa-demo")
        st.divider()
        dialog = st.session_state.dialogs.setdefault(persona_id, [])
        with st.container(key="sidebar-actions"):
            if st.button("Начать диалог заново", disabled=not dialog):
                dialog.clear()
                st.rerun()
        text("caption", f"Демо-снимок на {config.demo_date().strftime('%d.%m.%Y')}")
        text("caption", f"Журнал диалогов: {code(config.LOGS_DIR.name + '/')}", html=True)

    text("title headline-small", "Помогу с покупками и платежами")
    if dialog:
        for index, (question, turn) in enumerate(dialog):
            show_question(question, key=f"{persona_id}-{index}")
            with st.chat_message("assistant"):
                show_turn(turn, key=f"{persona_id}-{index}")
    else:
        text("lead", "Сравню корзину в Перекрёстке, Лавке и Самокате, подскажу, какой картой платить, какие категории кэшбэка выбрать, и посчитаю комиссию")
        text("caption", "Примеры вопросов из ТЗ")
        with st.container(key="chips"):
            for number, (_, query) in enumerate(TEST_QUERIES):
                if st.button(EXAMPLES[number], key=f"example-{number}"):
                    st.session_state.pending = query

    if prompt := st.chat_input("Например: где выгоднее купить молоко и хлеб"):
        st.session_state.pending = prompt
    if st.session_state.get("pending"):
        ask(agent, st.session_state.pop("pending"))
        st.rerun()  # перерисовать как обычно: диалог из истории, без примеров и с живой кнопкой «заново»


if __name__ == "__main__":  # Streamlit исполняет файл как скрипт; импорт модуля нужен только тестам
    main()
