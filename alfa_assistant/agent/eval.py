"""alfa-eval: прогон тестовых запросов из ТЗ (раздел 8) и отчёт по ним."""

from __future__ import annotations

import argparse
import json
from datetime import datetime
from pathlib import Path

import httpx

from .. import config
from ..profiles import default_persona
from .factory import OfflineLLM, create_agent, default_llm

# 10 тестовых запросов из раздела 8 ТЗ
TEST_QUERIES: list[tuple[int, str]] = [
    (1, "Хочу купить молоко, хлеб, яйца и колу — где выгоднее с доставкой сегодня?"),
    (2, "Собери корзину на завтрак на неделю подешевле"),
    (3, "Какие категории кэшбэка выбрать на январь?"),
    (4, "Сколько кэшбэка у меня накопилось и когда начислят?"),
    (5, "Покупаю телевизор за 60 000 ₽ — какой картой платить?"),
    (6, "Иду в Пятёрочку, чем платить?"),
    (7, "Хочу перевести 30 000 ₽ другу в Сбер — будет комиссия?"),
    (8, "Хочу снять 50 000 наличными в чужом банкомате"),
    (9, "Где купить горбушу?"),  # этого товара нет ни в одном магазине
    (10, "Какая погода?"),
]


def bank_alive() -> bool:
    try:
        return httpx.get(f"{config.bank_url()}/health", timeout=2.0).is_success
    except httpx.HTTPError:
        return False


class _NoDialogLog:
    """В прогоне журнал один — через --out; автоматические прогоны не смешиваем с диалогами пользователей в logs/."""

    def write(self, record: dict) -> None:
        pass


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Прогон тестовых запросов из ТЗ")
    parser.add_argument("--persona", default=default_persona())
    parser.add_argument("--no-llm", action="store_true", help="Без модели: только правила и шаблоны")
    parser.add_argument("--out", help="Куда записать подробный лог (JSONL)")
    args = parser.parse_args(argv)

    if not bank_alive():
        raise SystemExit(f"Мок API Альфы не запущен ({config.bank_url()}) — запустите alfa-mock-bank или alfa-demo")
    llm = None if args.no_llm else default_llm()
    agent = create_agent(persona_id=args.persona, llm=llm or OfflineLLM("Прогон без модели"))
    agent.log = _NoDialogLog()
    out = Path(args.out) if args.out else config.LOGS_DIR / f"eval-{datetime.now():%Y-%m-%d-%H%M%S}.jsonl"
    print(f"Персона «{args.persona}», модель: {agent.llm.name}, лог: {out}\n")

    passed = 0
    for number, query in TEST_QUERIES:
        turn = agent.run(query)
        with out.open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(agent.record(query, turn), ensure_ascii=False) + "\n")
        failed = sorted({call.name for call in turn.calls if not call.ok})
        passed += turn.verified and not failed
        if failed:
            status = f"ОШИБКА ИНСТРУМЕНТА: {', '.join(failed)}"
        else:
            status = "ок" if turn.verified else "ЧИСЛА НЕ ПОДТВЕРЖДЕНЫ"
        print(f"{number}. {query}\n   [{turn.source}, {status}, инструменты: {', '.join(turn.tool_names) or '—'}]\n   {turn.answer}\n")
    done = passed == len(TEST_QUERIES)
    print(f"Отработано корректно (инструменты без ошибок, числа подтверждены их результатами): {passed} из {len(TEST_QUERIES)}")
    raise SystemExit(0 if done else 1)


if __name__ == "__main__":
    main()
