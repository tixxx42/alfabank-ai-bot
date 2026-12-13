import json

import pytest

from alfa_assistant.agent import templates
from alfa_assistant.agent.eval import TEST_QUERIES
from alfa_assistant.agent.factory import OfflineLLM
from alfa_assistant.agent.llm import LLMError, FakeLLM, tool_call
from alfa_assistant.agent.router import BREAKFAST, amount_in, products_in, route
from alfa_assistant.agent.tools import find_category, find_merchant
from alfa_assistant.agent.verify import allowed_numbers, numbers_in, verify
from alfa_assistant.editorial import NBSP, NB_HYPHEN, NNBSP

# --- проверка чисел ---


@pytest.mark.parametrize("text, expected", [
    ("Итого 1 284 ₽", ["1284"]),
    ("89,90 ₽ и 0,5%", ["89.9", "0.5"]),
    ("1 244,50 ₽", ["1244.5"]),
    ("Дешевле на 2 400 ₽ (5%)", ["2400", "5"]),
    ("1. Молоко 89,90 ₽\n2. Хлеб 54,60 ₽", ["89.9", "54.6"]),  # номера списка — не числа из расчётов
    ("Начислят 05.01.2027", ["date:2027-01-05"]),  # дата — единый токен, а не три числа
    ("Начислят 7 декабря 2026", ["date:2026-12-07"]),  # «7» и «2026» по отдельности больше не проходят
    ("Молоко 3,2% 1 л", ["3.2", "1"]),
    ("Код 124400 коп", ["124400"]),
])
def test_numbers_in(text, expected):
    assert numbers_in(text) == expected


def test_numbers_with_nbsp_separators():
    assert numbers_in("1\u00a0244\u00a0₽ и 1\u202f500,00") == ["1244", "1500"]
    assert numbers_in("007 и 0,050") == ["7", "0.05"]


def test_dates_are_verified_as_a_whole():
    """«Когда начислят?» — дата из ответа модели должна совпасть с датой из инструмента целиком: и день, и месяц, и год."""
    allowed = allowed_numbers(['{"payout_date": "7 декабря 2026", "payOutDate": "2027-01-05T00:00:00Z", "amount": 350}'])
    for answer in ("Начислят 7 декабря 2026", "Начислят 07.12.2026", "Начислят 7 Декабря 2026 года"):
        assert verify(answer, allowed) == (True, []), answer
    assert verify("Начислят 5 января 2027", allowed) == (True, [])  # ISO-дата из результата тоже источник
    assert verify("Начислят 05.01.27", allowed) == (True, [])  # двузначный год
    assert verify("Начислят 7 ноября 2026", allowed) == (False, ["date:2026-11-07"])  # верный день, чужой месяц
    assert verify("Начислят 08.12.2026", allowed) == (False, ["date:2026-12-08"])
    assert verify("Начислят 7 декабря 2027", allowed) == (False, ["date:2027-12-07"])  # верный день и месяц, чужой год
    march = allowed_numbers(["1 марта 2026"])
    assert verify("1 марта 2026", march) == (True, []) and verify("01.03.2026", march) == (True, [])
    assert verify("1 мая 2026", march) == (False, ["date:2026-05-01"])  # «март» и «ма(я)» — разные месяцы


def test_verify_against_tool_payload():
    payload = json.dumps({"total": {"kop": 124400, "rub": "1\u00a0244\u00a0₽"}, "percent": 5}, ensure_ascii=False)
    allowed = allowed_numbers([payload])
    assert verify("Итого 1 244 ₽, кэшбэк 5%", allowed) == (True, [])
    assert verify("Итого 1 244 ₽ — это 124400 коп", allowed) == (True, [])
    assert verify("Итого 1 284 ₽", allowed) == (False, ["1284"])  # модель переставила цифры
    assert verify("Кэшбэк 62 ₽", allowed) == (False, ["62"])  # модель посчитала сама


def test_verify_ignores_list_markers_and_accepts_user_numbers():
    allowed = allowed_numbers(['{"a": "10 ₽"}'], extra=["перевести 30 000 ₽"])
    assert verify("1. 10 ₽\n2. 30 000 ₽", allowed) == (True, [])


# --- маршрутизатор и разбор запроса ---


@pytest.mark.parametrize("text, kop", [
    ("Покупаю телевизор за 60 000 ₽", 6000000),
    ("Хочу перевести 30 000 ₽ другу", 3000000),
    ("Хочу снять 50 000 наличными в чужом банкомате", 5000000),  # сумма без знака валюты
    ("Переведи 30000 рублей", 3000000),
    ("это стоит 1 500,50 ₽", 150050),
    ("Какая погода?", None),
])
def test_amount_in(text, kop):
    assert amount_in(text) == kop


def test_products_in_understands_word_forms():
    assert products_in("Хочу купить молоко, хлеб, яйца и колу — где выгоднее?") == ["milk_32_1l", "bread_white", "eggs_c10", "cola_05"]
    assert products_in("Где купить горбушу?") == ["salmon_1kg"]
    assert products_in("Какая погода?") == []


def test_find_merchant_and_category():
    assert find_merchant("Иду в Пятёрочку").key == "pyaterochka"
    assert find_merchant("покупаю в М.Видео").key == "mvideo"
    assert find_merchant("в Лавке").key == "lavka"
    assert find_merchant("в Яндекс Такси").key == "yandex_taxi"
    assert find_merchant("непонятно где") is None
    assert find_category("телевизор") == "Электроника и техника"
    assert find_category("обед в кафе") == "Кафе и рестораны"
    assert find_category(None, "Аптека 36,6") == "Аптеки"


EXPECTED_TOOLS = {
    1: ["compare_basket_prices"], 2: ["compare_basket_prices"], 3: ["recommend_cashback_categories"],
    4: ["cashback_summary"], 5: ["which_card"], 6: ["which_card"], 7: ["check_fee"], 8: ["check_fee"],
    9: ["compare_basket_prices"], 10: [],
}


@pytest.mark.parametrize("number, query", TEST_QUERIES, ids=[str(number) for number, _ in TEST_QUERIES])
def test_routes_for_tz_queries(number, query):
    assert [item.tool for item in route(query)] == EXPECTED_TOOLS[number]


def test_fee_route_detects_method():
    assert route("Будет ли комиссия за перевод по СБП?")[0].arguments["operation"] == "sbp_transfer"
    assert route("Хочу перевести 5000 по номеру карты")[0].arguments["operation"] == "card_transfer"
    assert route("Сколько стоит снятие в банкомате Альфы?")[0].arguments["operation"] == "cash"
    assert route("снять 10 000 в банкомате другого банка")[0].arguments["operation"] == "cash_other_atm"
    assert route("снятие наличных другу в банкомате Альфы")[0].arguments["operation"] == "cash"  # «другу» — не про чужой банкомат
    assert route("Какая погода?") == []


# --- агент без модели: правила и шаблоны на 10 запросах ТЗ ---


@pytest.mark.parametrize("persona", ["student", "couple", "pensioner", "multibank"])
@pytest.mark.parametrize("number, query", TEST_QUERIES, ids=[str(number) for number, _ in TEST_QUERIES])
def test_rules_mode_answers_tz_queries(agent_factory, persona, number, query):
    """Модель недоступна: агент понимает запрос по правилам, вызывает нужный инструмент, и все числа подтверждены."""
    agent = agent_factory(persona, llm=OfflineLLM("тест без модели"))
    turn = agent.run(query)
    assert turn.source == "rules" and turn.error == "тест без модели", persona
    assert turn.tool_names == EXPECTED_TOOLS[number], (persona, turn.answer)
    assert turn.verified, (persona, turn.answer, turn.unknown_numbers)
    assert turn.calls and all(call.ok for call in turn.calls) or number == 10


def test_rules_mode_answers_content(agent_factory):
    agent = agent_factory("student", llm=OfflineLLM("тест"))
    cash = agent.run("Хочу снять 50 000 наличными в чужом банкомате")
    # текст доведён по редполитике банка: узкий неразрывный пробел в суммах, длинное тире прибито к слову
    assert cash.answer.startswith(
        f"Снятие наличных в{NBSP}банкомате другого банка{NBSP}— без{NBSP}комиссии: "
        f"бесплатный лимит 100{NNBSP}000{NNBSP}₽ в{NBSP}месяц"
    )
    transfer = agent.run("Хочу перевести 30 000 ₽ другу в Сбер — будет комиссия?")
    assert f"комиссия 1,95% от{NBSP}30{NNBSP}000{NNBSP}₽ = 585{NNBSP}₽" in transfer.answer  # реальный тариф Альфы
    assert transfer.answer.endswith(f"Дешевле всего{NBSP}— перевод в{NBSP}другой банк по{NBSP}СБП: без{NBSP}комиссии. Экономия 585{NNBSP}₽.")
    nowhere = agent.run("Где купить горбушу?")  # названия партнёров — без кавычек, в предложном падеже
    assert nowhere.answer == (
        f"К{NBSP}сожалению, горбуша с/м 1 кг нет ни{NBSP}в{NBSP}одном магазине{NBSP}— "
        f"ни{NBSP}в{NBSP}Перекрёстке, ни{NBSP}в{NBSP}Лавке, ни{NBSP}в{NBSP}Самокате."
    )
    weather = agent.run("Какая погода?")
    assert weather.answer == f"Я{NBSP}помогаю с{NBSP}покупками и{NBSP}платежами: сравню корзину в{NBSP}магазинах и{NBSP}подскажу, какой картой платить, подберу категории кэшбэка, посчитаю кэшбэк и{NBSP}проверю комиссию. Спросите об{NBSP}этом."
    assert weather.calls == []
    tv = agent.run("Покупаю телевизор за 60 000 ₽ — какой картой платить?")
    assert tv.actions() == []  # название карты — без кавычек, дефис в нём неразрывный
    assert tv.answer == f"За{NBSP}покупку на{NBSP}60{NNBSP}000{NNBSP}₽ в{NBSP}категории «Электроника и{NBSP}техника» платите картой Альфа{NB_HYPHEN}Карта: вернётся 600{NNBSP}₽ (1%)."
    basket = agent.run("Хочу купить молоко, хлеб, яйца и колу — где выгоднее с доставкой сегодня?")
    assert basket.answer.startswith(f"Дешевле всего{NBSP}— Самокат с{NBSP}доставкой: 562,60{NNBSP}₽ (товары 413,60{NNBSP}₽ + доставка 149{NNBSP}₽).")
    assert basket.actions() == [{"label": "Открыть корзину в Самокате", "store": "samokat", "total": f"562,60{NNBSP}₽"}]


def test_rules_mode_uses_other_bank_card_when_it_is_better(agent_factory):
    agent = agent_factory("multibank", llm=OfflineLLM("тест"))
    turn = agent.run("Покупаю телевизор за 60 000 ₽ — какой картой платить?")
    assert f"платите картой Дебетовая T{NB_HYPHEN}Банка (Т{NB_HYPHEN}Банк): вернётся 3{NNBSP}000{NNBSP}₽ (5%)" in turn.answer
    assert f"разница 2{NNBSP}400{NNBSP}₽" in turn.answer
    pensioner = agent_factory("pensioner", llm=OfflineLLM("тест")).run("Иду в Пятёрочку, чем платить?")
    assert f"вернётся 6% (1%{NBSP}— базовый процент + 5%{NBSP}— лояльность X5)" in pensioner.answer  # карта привязана к X5
    assert pensioner.answer.endswith(f"Назовите сумму покупки{NBSP}— посчитаю кэшбэк в{NBSP}рублях.")  # сумма не названа — только проценты


# --- шаблоны: числа только из результатов инструментов ---


def test_templates_pass_verification_for_every_persona_tool(agent_factory):
    for persona in ("student", "couple", "pensioner", "multibank"):
        agent = agent_factory(persona, llm=OfflineLLM("тест"))
        for _, query in TEST_QUERIES:
            for call in agent.run(query).calls:
                if call.ok:
                    payload = json.loads(call.payload)
                    if call.name in templates.RENDERERS:
                        text = templates.RENDERERS[call.name](payload)
                        assert verify(text, allowed_numbers([call.payload])) == (True, []), (persona, call.name, text)


def test_search_offers_the_basic_product_first(agent_factory):
    """Без уточнений («молоко», «хлеб») первым идёт базовый товар — тот же, что берёт маршрутизатор.
    Иначе модель собирала корзину из более дешёвых вариантов: 6 яиц вместо 10, батон вместо хлеба."""
    agent = agent_factory(llm=OfflineLLM("тест"))
    for word, expected in (("молоко", "milk_32_1l"), ("хлеб", "bread_white"), ("яйца", "eggs_c10"), ("кола", "cola_05")):
        candidates = agent.tools.execute("search_products", {"queries": [word]})["queries"][0]["candidates"]
        assert candidates[0]["base_key"] == expected and [c["base_key"] for c in candidates if c.get("basic")] == [expected], word
    assert products_in("Хочу купить молоко, хлеб, яйца и колу") == ["milk_32_1l", "bread_white", "eggs_c10", "cola_05"]  # маршрутизатор берёт те же


def test_search_for_a_set_returns_its_basic_products(agent_factory):
    """«Завтрак» — не товар, а набор: поиск отдаёт его базовые товары, те же, из которых маршрутизатор собирает корзину.
    Иначе модель искала в магазинах само слово «завтрак», ничего не находила и оставляла корзину правилам."""
    agent = agent_factory(llm=OfflineLLM("тест"))
    for word in ("завтрак", "на завтрак"):
        found = agent.tools.execute("search_products", {"queries": [word]})["queries"][0]
        assert found["set"] == BREAKFAST and [candidate["base_key"] for candidate in found["candidates"]] == BREAKFAST
        assert all(candidate["basic"] and candidate["in_stores"] == 3 for candidate in found["candidates"])


# --- агент с моделью (подставной) ---


def test_llm_answer_with_confirmed_numbers_is_used(agent_factory):
    llm = FakeLLM([
        tool_call("search_products", {"queries": ["молоко", "хлеб"]}),
        tool_call("compare_basket_prices", {"items": ["milk_32_1l", "bread_white"]}),
        {"role": "assistant", "content": "$template"},
    ])
    agent = agent_factory(llm=llm)
    turn = agent.run("где выгоднее молоко и хлеб")
    assert turn.source == "llm" and turn.verified and turn.raw_answer is None
    assert turn.tool_names == ["search_products", "compare_basket_prices"]
    assert turn.answer.startswith(f"Дешевле всего{NBSP}— Лавка")
    assert "tool_name" in llm.calls[-1][-1]  # модель видит, какой инструмент вернул результат


def test_invented_number_falls_back_to_template(agent_factory):
    llm = FakeLLM([
        tool_call("check_fee", {"amount_rub": 30000, "operation": "transfer"}),
        {"role": "assistant", "content": "$template+wrong"},
    ])
    turn = agent_factory(llm=llm).run("перевести 30 000")
    assert turn.source == "template" and turn.verified
    assert turn.raw_answer.endswith(f" Итого со{NBSP}скидкой 999 ₽.") and turn.rejected_numbers == ["999"]
    assert "999" not in turn.answer and f"585{NNBSP}₽" in turn.answer


def test_numbers_without_tools_trigger_rules(agent_factory):
    turn = agent_factory(llm=FakeLLM([{"role": "assistant", "content": "Комиссия будет 100 ₽."}])).run(
        "Хочу перевести 30 000 ₽ другу — будет комиссия?"
    )
    assert turn.source == "rules" and turn.tool_names == ["check_fee"]
    assert turn.raw_answer == "Комиссия будет 100 ₽." and turn.rejected_numbers == ["100"]
    assert "Комиссия будет 100" not in turn.answer and turn.verified


def test_answer_without_the_main_figure_falls_back_to_template(agent_factory):
    """Завтрак у пенсионера: модель назвала верные числа, но ценой корзины написала сумму за вычетом кэшбэка.
    Главной величины — итога — в ответе нет, показываем шаблон с настоящим итогом."""
    answer = f"Дешевле всего{NBSP}— Перекрёсток с{NBSP}доставкой: товары 631,50{NNBSP}₽ + доставка 199{NNBSP}₽."
    llm = FakeLLM([tool_call("compare_basket_prices", {"items": BREAKFAST}), {"role": "assistant", "content": answer}])
    turn = agent_factory(llm=llm).run("Собери корзину на завтрак на неделю подешевле")
    assert turn.source == "template" and turn.verified and turn.rejected_numbers == []
    assert turn.rejected_reason == f"не назвала главную величину результата (830,50{NNBSP}₽)"
    assert turn.answer.startswith(f"Дешевле всего{NBSP}— Перекрёсток с{NBSP}доставкой: 830,50{NNBSP}₽")


def test_zero_fee_in_words_is_accepted(agent_factory):
    """«Без комиссии» — это и есть нулевая комиссия: ответ модели не обязан писать «0 ₽».
    После типографики между словами неразрывный пробел — правило должно его пропускать."""
    llm = FakeLLM([
        tool_call("check_fee", {"amount_rub": 50000, "operation": "cash"}),
        {"role": "assistant", "content": f"В чужом банкомате снимайте по карте Альфа‑Карта без комиссии, остаток лимита 100 000{NNBSP}₽."},
    ])
    turn = agent_factory(llm=llm).run("Хочу снять 50 000 наличными в чужом банкомате")
    assert turn.source == "llm" and turn.raw_answer is None and turn.rejected_reason is None
    assert f"без{NBSP}комиссии" in turn.answer  # проверка прошла уже после типографики


def test_informal_address_falls_back_to_template(agent_factory):
    """«Выбирай СБП для бесплатного перевода» — банк обращается к клиенту на «вы»."""
    llm = FakeLLM([
        tool_call("check_fee", {"amount_rub": 30000, "operation": "transfer"}),
        {"role": "assistant", "content": f"По СБП с карты Альфа‑Карта{NBSP}— без комиссии: 0{NNBSP}₽. Выбирай СБП."},
    ])
    turn = agent_factory(llm=llm).run("Хочу перевести 30 000 ₽ другу в Сбер — будет комиссия?")
    assert turn.source == "template" and turn.verified and turn.rejected_numbers == []
    assert turn.rejected_reason == "обратилась к вам на «ты» («выбирай»)" and "Выбирай" not in turn.answer


def test_out_of_scope_answer_is_used_as_is(agent_factory):
    turn = agent_factory(llm=FakeLLM([{"role": "assistant", "content": "Я не умею узнавать погоду, но могу посчитать кэшбэк."}])).run(
        "Какая погода?"
    )
    assert turn.source == "llm" and turn.calls == [] and "погоду" in turn.answer


def test_answer_from_general_knowledge_triggers_rules(agent_factory):
    """На «где купить горбушу» модель ответила без инструментов, что рыба «наверняка есть в Перекрёстке». Нужны данные магазинов."""
    turn = agent_factory(llm=FakeLLM([{"role": "assistant", "content": "Горбушу можно купить в Перекрёстке или Лавке."}])).run("Где купить горбушу?")
    assert turn.source == "rules" and turn.tool_names == ["compare_basket_prices"]
    assert turn.answer == (
        f"К{NBSP}сожалению, горбуша с/м 1 кг нет ни{NBSP}в{NBSP}одном магазине{NBSP}— "
        f"ни{NBSP}в{NBSP}Перекрёстке, ни{NBSP}в{NBSP}Лавке, ни{NBSP}в{NBSP}Самокате."
    )
    assert turn.raw_answer == f"Горбушу можно купить в{NBSP}Перекрёстке или Лавке." and turn.rejected_numbers == []


def test_arguments_the_user_never_gave_are_dropped(agent_factory):
    """Модель добавляет свои аргументы: выдуманный магазин и количество «на неделю». Остаются только названные пользователем."""
    invented = tool_call("which_card", {"amount_rub": 60000, "merchant": "М.Видео"})
    weekly = tool_call("compare_basket_prices", {"items": [{"base_key": "milk_32_1l", "qty": 7}, {"base_key": "bread_white", "qty": 2}, "eggs_c10"]})
    agent = agent_factory(llm=FakeLLM([invented, {"role": "assistant", "content": "$template"}, invented, {"role": "assistant", "content": "$template"}, weekly, {"role": "assistant", "content": "$template"}]))
    tv = agent.run("Покупаю телевизор за 60 000 ₽ — какой картой платить?")
    assert tv.calls[0].arguments == {"amount_rub": 60000, "merchant": None, "category": "Электроника и техника"}  # магазин не назван — категория по слову «телевизор»
    named = agent.run("Иду в М.Видео за телевизором за 60 000 ₽ — какой картой платить?")
    assert named.calls[0].arguments["merchant"] == "М.Видео"  # названный магазин передаётся как есть
    basket = agent.run("Возьму 2 хлеба и молоко — где выгоднее?")  # «60 000» из прошлых вопросов количеством не стал
    assert basket.calls[0].arguments["items"] == [{"base_key": "milk_32_1l", "qty": 1}, {"base_key": "bread_white", "qty": 2}, "eggs_c10"]


def test_unavailable_model_is_reported_and_rules_take_over(agent_factory):
    turn = agent_factory(llm=FakeLLM(fail=LLMError("Ollama недоступна"))).run("Сколько кэшбэка у меня накопилось?")
    assert turn.source == "rules" and turn.tool_names == ["cashback_summary"] and turn.verified
    assert turn.error == "Ollama недоступна"
    assert turn.answer.startswith("Кэшбэка накоплено:")


def test_step_limit_ends_with_template(agent_factory):
    calls = [tool_call("cashback_summary", {"n": number}) for number in range(10)] + [{"role": "assistant", "content": "забыл"}]  # вызовы разные — повтора нет
    turn = agent_factory(llm=FakeLLM(calls), max_steps=3).run("сколько кэшбэка накопилось")
    assert len(turn.calls) == 3 and turn.source == "template" and turn.verified
    assert "шагов" in turn.error and turn.answer.startswith("Кэшбэка накоплено:")


def test_broken_tool_gives_clear_message(agent_factory):
    def broken_limits(card_id=None):
        raise RuntimeError("банк не отвечает")

    agent = agent_factory(llm=FakeLLM([tool_call("check_fee", {"amount_rub": 1000, "operation": "transfer"})]))
    agent.tools.bank.limits = broken_limits
    turn = agent.run("перевести 1000")
    assert turn.calls[0].ok is False and turn.error is None  # сбой инструмента — не сбой диалога
    assert turn.source == "template" and turn.verified
    assert turn.answer == "Не получилось посчитать: Сбой инструмента check_fee: RuntimeError: банк не отвечает"


def test_dialog_log_is_written(agent_factory, tmp_path):
    turn = agent_factory(llm=FakeLLM([{"role": "assistant", "content": "привет"}])).run("Сколько кэшбэка?")
    lines = (tmp_path / "dialog.jsonl").read_text(encoding="utf-8").strip().splitlines()
    record = json.loads(lines[-1])
    assert record["question"] == "Сколько кэшбэка?" and record["answer"] == turn.answer
    assert record["model"] == "fake" and record["persona"] == "student" and record["verified"]


def test_eval_counts_tool_errors_as_failures(capsys, bank_factory, hub, tmp_path, monkeypatch):
    """alfa-eval проверяет критерий готовности: ошибка инструмента — провал, а не «числа подтверждены» пустотой."""
    from alfa_assistant import config
    from alfa_assistant.agent import eval as evaluation, factory
    from alfa_assistant.agent.bank import BankError

    monkeypatch.setattr(config, "LOGS_DIR", tmp_path / "logs")
    monkeypatch.setattr(evaluation, "bank_alive", lambda: False)
    with pytest.raises(SystemExit, match="alfa-demo"):
        evaluation.main(["--no-llm"])  # без мока банка прогресс не проверить

    def broken(persona_id):
        client = bank_factory(persona_id)
        client.limits = lambda card_id=None: (_ for _ in ()).throw(BankError("банк не отвечает"))
        return client

    monkeypatch.setattr(evaluation, "bank_alive", lambda: True)
    monkeypatch.setattr(factory, "StoreHub", lambda: hub)
    monkeypatch.setattr(factory, "BankClient", broken)
    with pytest.raises(SystemExit) as failed:
        evaluation.main(["--no-llm", "--out", str(tmp_path / "eval.jsonl")])
    output = capsys.readouterr().out
    assert failed.value.code == 1 and "8 из 10" in output and "ОШИБКА ИНСТРУМЕНТА: check_fee" in output

    monkeypatch.setattr(factory, "BankClient", bank_factory)
    with pytest.raises(SystemExit) as passed:
        evaluation.main(["--no-llm", "--out", str(tmp_path / "eval.jsonl")])
    assert passed.value.code == 0 and "10 из 10" in capsys.readouterr().out
    assert len((tmp_path / "eval.jsonl").read_text(encoding="utf-8").strip().splitlines()) == 20


def test_failed_tool_calls_are_finished_by_rules(agent_factory):
    """Модель дважды ошиблась — несуществующий инструмент, плохие аргументы — и сдалась. Ошибки ей видны, а ответ считается по правилам."""
    llm = FakeLLM([
        tool_call("nope", {}),
        tool_call("check_fee", {"amount_rub": "abc", "operation": "transfer"}),
        {"role": "assistant", "content": "Не получилось посчитать: ошибка"},
    ])
    turn = agent_factory(llm=llm).run("перевести")
    assert [call.ok for call in turn.calls] == [False, False, True]
    errors = [message["content"] for message in llm.calls[-1] if message["role"] == "tool"]  # что модель видела о своих ошибках
    assert "Неизвестный инструмент" in errors[0] and "Неверные аргументы" in errors[1]
    assert turn.source == "template" and turn.verified and turn.raw_answer == f"Не{NBSP}получилось посчитать: ошибка"  # текст модели тоже доводится по редполитике
    assert turn.answer != turn.raw_answer and "перевод" in turn.answer.lower()


def test_model_stopping_halfway_gets_the_rest_from_rules(agent_factory):
    """На «завтрак на неделю» модель поискала товары и вернула пустой ответ — корзину досчитываем по правилам."""
    llm = FakeLLM([tool_call("search_products", {"queries": ["яйца", "хлеб"]}), {"role": "assistant", "content": ""}])
    turn = agent_factory(llm=llm).run("Собери корзину на завтрак на неделю подешевле")
    assert turn.source == "template" and turn.tool_names == ["search_products", "compare_basket_prices"]
    items = [item["base_key"] if isinstance(item, dict) else item for item in turn.calls[1].arguments["items"]]
    assert items == BREAKFAST and turn.answer.startswith(f"Дешевле всего{NBSP}— Перекрёсток")


def test_model_repeating_the_same_call_is_stopped(agent_factory):
    """На «завтрак» модель трижды искала по словам запроса («завтрак», «на неделю») и ничего не находила —
    повтор того же вызова останавливает её, корзину досчитывают правила."""
    search = tool_call("search_products", {"queries": ["завтрак", "на неделю"]})
    llm = FakeLLM([search, search, search, {"role": "assistant", "content": ""}])
    turn = agent_factory(llm=llm).run("Собери корзину на завтрак на неделю подешевле")
    assert turn.source == "template" and turn.error and "повторяет вызов search_products" in turn.error
    assert turn.tool_names == ["search_products", "compare_basket_prices"]  # один поиск вместо трёх
    assert len(llm.calls) == 2  # третьего обращения к модели не было
    assert turn.answer.startswith(f"Дешевле всего{NBSP}— Перекрёсток")


def test_percent_only_result_carries_no_roubles(agent_factory):
    """Сумма не названа — в результате инструмента нет рублей: иначе модель пишет «вернётся 5% (0 ₽)»."""
    result = agent_factory(llm=OfflineLLM("тест")).tools.execute("which_card", {"merchant": "Пятёрочка"})
    assert result["percent_only"] and result["best"]["percent"]["text"] == "5%"
    assert all(row["cashback"] is None for row in result["ranking"])  # остались только проценты
    assert all(part["amount"] is None for row in result["ranking"] for part in row["parts"])
