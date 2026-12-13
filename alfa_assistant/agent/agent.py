"""Агент: цикл tool calling с локальной LLM, проверка чисел и запасной ответ по шаблону."""

from __future__ import annotations

import json
import logging
import re
import time
from dataclasses import dataclass, field
from datetime import datetime

from .. import config, editorial
from ..dates import fmt_date
from ..formatting import fmt_rub
from ..generator.catalogs import STORE_PREPOSITIONAL
from . import templates
from .bank import BankClient
from .llm import LLMError, OllamaLLM, to_ollama_tools
from .router import route
from .tools import TOOL_NAMES, TOOLS, ToolKit, find_category, find_merchant
from .verify import allowed_numbers, numbers_in, verify

logger = logging.getLogger(__name__)
HISTORY = 6  # сколько прошлых сообщений помнить
# Число до 99, сказанное пользователем, — не часть суммы с разрядами («60 000») и не года
_SAID_NUMBER = re.compile(r"(?<!\d)\d{1,2}(?!\d|[\s\u00a0\u202f]\d{3})")
# Повелительное наклонение на «ты»: банк обращается к клиенту на «вы», а модель срывается в последней фразе
_INFORMAL = re.compile(
    r"(?<![\w-])(выбирай|плати|заплати|скажи|посмотри|проверь|используй|позвони|пиши|зайди|заходи|открой|нажми|передай|укажи|"
    r"запомни|держи|бери|попробуй|убери|добавь|оставь|сохрани|сравни|посчитай|спроси)(?![\w-])",
    re.IGNORECASE,
)
_ZERO_FEE = re.compile(r"без\s+комиссии|бесплатн", re.IGNORECASE)  # нулевая комиссия, сказанная словами (после типографики — с неразрывным пробелом)
# Главная величина результата инструмента — ответ модели обязан её назвать
_MAIN_FIGURE = {
    "compare_basket_prices": lambda result: [result["best"]["total"]["rub"]],
    "which_card": lambda result: [result["best"]["percent"]["text"]] + ([result["best"]["cashback"]["rub"]] if result["best"].get("cashback") else []),
    "check_fee": lambda result: [result["best"]["fee"]["rub"]],
    "cashback_summary": lambda result: [result["total_balance"]["rub"]],
}

SYSTEM_PROMPT = """Ты — ассистент по платежам и покупкам. Помогаешь покупать и платить выгоднее: собираешь корзину в магазинах и советуешь, где и какой картой платить, подбираешь категории кэшбэка, считаешь кэшбэк и предупреждаешь о комиссиях.

Как работать:
1. Сначала вызови нужный инструмент. Все суммы, проценты и даты бери только из его результата: сам ничего не считай, не округляй и не переставляй разряды — записывай числа посимвольно, как в результате. Если в результате несколько карт, рядом с каждой суммой называй карту, к которой она относится.
2. В аргументы инструмента подставляй только то, что назвал пользователь. Магазин не назван — передай category, merchant не придумывай. Количество (qty) передавай, только если пользователь его назвал.
3. Для корзины: search_products → возьми для каждого товара кандидата с «basic»: true — его имеет в виду пользователь без уточнений; другой вариант — только если пользователь назвал признаки товара («хлеб бородинский») → compare_basket_prices. Пользователь назвал набор, а не товары («завтрак») — поиск сам вернёт товары набора, собери корзину из них.
4. Отвечай коротко и конкретно: две-пять строк, сразу с цифрами. Объясни, почему так выгодно. Выгода 0 ₽ — не упоминай её.
5. Товара нет — скажи прямо. Ничего не заказывай и не оплачивай: заказ делает пользователь в приложении магазина.
6. Если вопрос не о покупках, картах, кэшбэке и комиссиях — вежливо скажи, с чем ты можешь помочь, и вернись к своим функциям.

Оформление текста — по правилам банка:
- Названия карт, магазинов и партнёров пиши без кавычек: «платите картой Альфа-Карта», «в Перекрёстке». Кавычки «» — только когда перед названием есть обобщающее слово: «в магазине «Перекрёсток»», «в категории «Аптеки»». Название карты пиши точно, как в поле name результата инструмента.
- Длинное тире «—» — в обычном тексте, среднее тире «–» — в диапазонах: «15 – 30 минут».
- Знак процента слитно с цифрой: «5%». Пиши «вы» со строчной буквы, на «ты» не переходи.
- Даты пиши словами и без слова «года»: «7 декабря 2026».

Формат ответа про корзину: «Дешевле всего — [магазин] с доставкой: [итог] (товары [сумма] + доставка [сумма]). Платите картой [карта]: вернётся [кэшбэк] ([процент]). Выгода против самого дорогого варианта ([магазин], [итог]) — [разница]». Если выгода 0 ₽ — последнее предложение опусти."""


@dataclass
class ToolCall:
    name: str
    arguments: dict
    ok: bool
    payload: str
    seconds: float

    def result(self) -> dict:
        return json.loads(self.payload)


@dataclass
class Turn:
    answer: str
    source: str  # llm — ответ модели; template — шаблон по результатам инструментов; rules — шаблон по маршрутизатору
    calls: list[ToolCall] = field(default_factory=list)
    verified: bool = True
    unknown_numbers: list[str] = field(default_factory=list)
    raw_answer: str | None = None  # что сказала модель, если её ответ не прошёл проверку
    rejected_numbers: list[str] = field(default_factory=list)  # числа из ответа модели, которых не было в результатах инструментов
    rejected_reason: str | None = None  # чем ответ модели не угодил, кроме чисел: обратилась на «ты» или не назвала главную величину
    error: str | None = None
    seconds: float = 0.0

    @property
    def tool_names(self) -> list[str]:
        return [call.name for call in self.calls]

    def actions(self) -> list[dict]:
        """Кнопки-заглушки для интерфейса: в MVP заказ и оплата — в приложении магазина."""
        for call in reversed(self.calls):
            if call.ok and call.name == "compare_basket_prices" and call.result().get("best"):
                best = call.result()["best"]
                store = STORE_PREPOSITIONAL.get(best["store"], f"«{best['name']}»")
                return [{"label": f"Открыть корзину в {store}", "store": best["store"], "total": best["total"]["rub"]}]
        return []


class DialogLog:
    """Журнал диалогов в JSONL — по строке на реплику. Пригодится для разбора тестов с пользователями."""

    def __init__(self, path=None):
        self.path = path or config.LOGS_DIR / f"dialogs-{datetime.now():%Y-%m-%d}.jsonl"

    def write(self, record: dict) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(record, ensure_ascii=False) + "\n")


class Agent:
    def __init__(self, bank: BankClient, llm=None, hub=None, max_steps: int = 8, log: DialogLog | None = None, on_event=None):
        self.tools = ToolKit(bank, hub)
        self.llm = llm or OllamaLLM()
        self.max_steps = max_steps
        self.log = log if log is not None else DialogLog()
        self.bank = bank
        self.on_event = on_event  # уведомление о каждом шаге — интерфейс показывает ход выполнения, пока модель думает

    def _emit(self, event: dict) -> None:
        if self.on_event is not None:
            try:
                self.on_event(event)
            except Exception:  # индикатор прогресса не должен мешать диалогу
                logger.exception("Индикатор хода выполнения сломался")

    def run(self, text: str, history: list[dict] | None = None) -> Turn:
        started = time.monotonic()
        calls: list[ToolCall] = []
        raw, error = None, None
        messages = [{"role": "system", "content": SYSTEM_PROMPT}, *(history or [])[-HISTORY:], {"role": "user", "content": text}]
        try:
            raw = self._converse(messages, calls)
        except LLMError as exc:
            error = str(exc)
        except Exception as exc:  # непредвиденный сбой не должен оставлять пользователя без ответа
            error = f"Сбой в диалоге с моделью: {type(exc).__name__}: {exc}"

        extra = (text, fmt_date(config.demo_date()), config.demo_date().isoformat())  # числа из вопроса и дата снимка — можно
        model_ok, rejected = verify(raw, allowed_numbers((c.payload for c in calls), extra)) if raw else (False, [])
        called = {call.name for call in calls if call.ok}
        missing = [item for item in route(text) if item.tool not in called]
        reason = None
        if model_ok and missing:
            model_ok = False  # модель обошлась без инструмента, которым считается ответ, — ответила «из головы» или по чужим данным
        elif model_ok:
            reason = _wording_fault(raw, calls)
            model_ok = reason is None
        if model_ok:
            answer, source, ok, unknown = raw, "llm", True, []
        else:
            routed = not calls  # модель не помогла — действуем по правилам
            self._follow(missing, calls)  # если помогла не до конца — досчитываем то, что она пропустила
            answer = self._template(calls, text)
            source = "rules" if routed else "template"
            ok, unknown = verify(answer, allowed_numbers((c.payload for c in calls), extra))
        turn = Turn(
            answer=answer, source=source, calls=calls, verified=ok, unknown_numbers=unknown,
            raw_answer=raw if raw and not model_ok else None, rejected_numbers=rejected, rejected_reason=reason,
            error=error, seconds=time.monotonic() - started,
        )
        try:
            self.log.write(self.record(text, turn))
        except OSError as exc:  # журнал не должен мешать ответить
            turn.error = turn.error or f"Не удалось записать журнал диалога: {exc}"
        return turn

    def _converse(self, messages: list[dict], calls: list[ToolCall]) -> str:
        """Цикл tool calling: возвращает текст модели. Если она истратила лимит шагов — LLMError, ответит шаблон."""
        seen: set[tuple[str, str]] = set()  # (инструмент, аргументы) уже выполненных вызовов
        for _ in range(self.max_steps):
            self._emit({"type": "model"})
            message = self.llm.chat(messages, to_ollama_tools(TOOLS))
            tool_calls = message.get("tool_calls") or []
            if not tool_calls:
                return editorial.typograph((message.get("content") or "").strip())
            messages.append({"role": "assistant", "content": message.get("content") or "", "tool_calls": tool_calls})
            for call in tool_calls:
                function = call.get("function") or {}
                arguments = function.get("arguments") if isinstance(function.get("arguments"), dict) else {}
                arguments = self._grounded(function.get("name"), arguments, messages)
                key = (function.get("name"), json.dumps(arguments, sort_keys=True, ensure_ascii=False))
                if key in seen:  # результат был бы тот же — модель застряла, дальше досчитают правила
                    raise LLMError(f"Модель повторяет вызов {function.get('name')} с теми же аргументами — отвечаю по шаблону")
                seen.add(key)
                started = time.monotonic()
                result = self.tools.execute(function.get("name"), arguments)
                payload = json.dumps(result, ensure_ascii=False)
                made = ToolCall(function.get("name"), arguments, "error" not in result, payload, time.monotonic() - started)
                calls.append(made)
                self._emit({"type": "tool", "call": made})
                messages.append({"role": "tool", "content": payload, "tool_name": function.get("name")})
        raise LLMError(f"Модель не уложилась в {self.max_steps} шагов и не дала ответ — отвечаю по шаблону")

    @staticmethod
    def _grounded(name: str, arguments: dict, messages: list[dict]) -> dict:
        """Аргументы, которых пользователь не называл, убираются: модель может добавить их от себя.
        Магазин — только названный пользователем (иначе категория по словам запроса); количество — только названное."""
        said = " ".join(str(message.get("content") or "") for message in messages if message.get("role") == "user")
        if name == "which_card" and arguments.get("merchant") and not find_merchant(said):
            arguments = {**arguments, "merchant": None, "category": arguments.get("category") or find_category(said)}
        if name == "compare_basket_prices" and isinstance(arguments.get("items"), list):
            numbers = set(_SAID_NUMBER.findall(said))
            items = []
            for item in arguments["items"]:
                if isinstance(item, dict) and item.get("qty") not in (None, 1):
                    item = {**item, "qty": int(item["qty"]) if str(item["qty"]) in numbers else 1}
                items.append(item)
            arguments = {**arguments, "items": items}
        return arguments

    def _follow(self, items: list, calls: list[ToolCall]) -> None:
        """Вызвать инструменты по маршрутизатору — все или только те, до которых модель не дошла."""
        for item in items:
            started = time.monotonic()
            result = self.tools.execute(item.tool, item.arguments)
            payload = json.dumps(result, ensure_ascii=False)
            made = ToolCall(item.tool, item.arguments, "error" not in result, payload, time.monotonic() - started)
            calls.append(made)
            self._emit({"type": "tool", "call": made})

    def _template(self, calls: list[ToolCall], text: str) -> str:
        """Ответ по шаблону из результатов инструментов; текст доводится по редполитике банка."""
        for name, render in templates.RENDERERS.items():  # приоритет: корзина > карта > категории > сводка > комиссия > поиск
            call = next((c for c in reversed(calls) if c.name == name and c.ok), None)
            if call is None:
                continue
            result = call.result()
            if "error" in result:
                return f"Не получилось посчитать: {result['error']}"
            return editorial.typograph(render(result))
        failed = next((c for c in reversed(calls) if not c.ok), None)
        if failed:
            try:
                return f"Не получилось посчитать: {failed.result().get('error', 'неизвестная ошибка')}"
            except ValueError:
                return f"Не получилось посчитать: {failed.payload}"
        return editorial.typograph(templates.OUT_OF_SCOPE if not route(text) else templates.FAILURE)

    def record(self, text: str, turn: Turn) -> dict:
        return {
            "ts": datetime.now().isoformat(timespec="seconds"),
            "persona": self.bank.persona_id,
            "model": self.llm.name,
            "question": text,
            "answer": turn.answer,
            "source": turn.source,
            "verified": turn.verified,
            "unknown_numbers": turn.unknown_numbers,
            "raw_answer": turn.raw_answer,
            "rejected_numbers": turn.rejected_numbers,
            "rejected_reason": turn.rejected_reason,
            "error": turn.error,
            "seconds": round(turn.seconds, 2),
            "calls": [
                {"tool": c.name, "arguments": c.arguments, "ok": c.ok, "seconds": round(c.seconds, 2), "result": c.payload[:6000]}
                for c in turn.calls
            ],
        }


def _main_figures(calls: list[ToolCall]) -> list[tuple[str, str]]:
    """Главные величины последних успешных результатов: (число в виде numbers_in, как оно записано в результате)."""
    last = {}
    for call in calls:
        if call.ok and call.name in _MAIN_FIGURE and (call.name == "cashback_summary" or call.result().get("best")):
            last[call.name] = call.result()
    return [(number, text) for name, result in last.items() for text in _MAIN_FIGURE[name](result) for number in numbers_in(text)]


def _wording_fault(answer: str, calls: list[ToolCall]) -> str | None:
    """Ответ модели с верными числами всё равно не принимается, если он уходит от главного: обращается к клиенту
    на «ты» или не называет главную величину результата — например, пишет ценой корзины сумму за вычетом кэшбэка.
    Возвращает причину или None."""
    informal = _INFORMAL.search(answer)
    if informal:
        return f"обратилась к вам на «ты» («{informal.group(0).lower()}»)"
    said = set(numbers_in(answer))
    skipped = [figure for figure in _main_figures(calls) if figure[0] not in said and not (figure[0] == "0" and _ZERO_FEE.search(answer))]
    if skipped:
        return "не назвала главную величину результата (" + ", ".join(text for _, text in skipped) + ")"
    return None


__all__ = ["Agent", "DialogLog", "SYSTEM_PROMPT", "Turn", "ToolCall", "TOOL_NAMES", "fmt_rub"]
