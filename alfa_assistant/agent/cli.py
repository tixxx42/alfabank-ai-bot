"""alfa-chat: диалог с ассистентом в консоли. Одним запросом: alfa-chat --query "где дешевле молоко и хлеб"."""

from __future__ import annotations

import argparse
import json

from ..profiles import default_persona, list_personas
from .factory import create_agent


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Чат с ассистентом в консоли")
    parser.add_argument("--persona", default=default_persona(), help="Персона демо-данных")
    parser.add_argument("--query", help="Задать один вопрос и выйти")
    parser.add_argument("--trace", action="store_true", help="Показать вызовы инструментов и проверку чисел")
    args = parser.parse_args(argv)

    agent = create_agent(persona_id=args.persona)
    print(f"Персона: {args.persona} | модель: {agent.llm.name}" + ("" if agent.llm.available() else " (LLM нет — ответ по правилам)"))
    if not args.query:
        print("Персоны: " + ", ".join(p["id"] for p in list_personas()))
        print("Введите вопрос (пустая строка — выход).")
    history: list[dict] = []
    try:
        while True:
            text = args.query or input("\n> ").strip()
            if not text:
                break
            turn = agent.run(text, history)
            history += [{"role": "user", "content": text}, {"role": "assistant", "content": turn.answer}]
            print(f"\n{turn.answer}\n")
            if args.trace:
                print(f"[источник: {turn.source}, числа подтверждены: {turn.verified}, шагов: {len(turn.calls)}, {turn.seconds:.1f} с]")
                for call in turn.calls:
                    print(f"  → {call.name} {json.dumps(call.arguments, ensure_ascii=False)}")
                if turn.raw_answer:
                    why = turn.rejected_reason or "числа без подтверждения: " + (", ".join(turn.rejected_numbers) or "—")
                    print(f"  ! ответ модели не прошёл проверку ({why}):")
                    print(f"    {turn.raw_answer}")
                if turn.error:
                    print(f"  ! {turn.error}")
            if args.query:
                break
    except (KeyboardInterrupt, EOFError):
        pass
