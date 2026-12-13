"""alfa-gen-data: перегенерировать демо-данные (персоны и каталоги магазинов) в data/generated."""

from __future__ import annotations

import json
from pathlib import Path

from .. import config
from ..formatting import fmt_rub
from .catalogs import generate_stores
from .operations import generate_all


def _write(path: Path, data: dict) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")


def main() -> None:
    today, seed = config.demo_date(), config.SEED
    config.GENERATED_DIR.mkdir(parents=True, exist_ok=True)
    config.STORES_DIR.mkdir(parents=True, exist_ok=True)
    print(f"Демо-данные на {today.isoformat()}, seed {seed}")

    for persona_id, data in generate_all(today, seed).items():
        _write(config.GENERATED_DIR / f"{persona_id}.json", data)
        ops = data["operations"]
        with_fee = sum(1 for op in ops if op["fee"])
        cashback = sum(op["loyalty"]["amount"]["value"] for op in ops if op["loyalty"])
        print(f"  {persona_id:12} операций {len(ops)}, с комиссией {with_fee}, кэшбэка начислено {fmt_rub(cashback)}")

    for store, catalog in generate_stores(today, seed).items():
        _write(config.STORES_DIR / f"{store}.json", catalog)
        in_stock = sum(1 for p in catalog["products"] if p["in_stock"])
        print(f"  {catalog['display_name']:12} в наличии {in_stock}/{len(catalog['products'])} товаров, акций {len(catalog['promotions'])}")


if __name__ == "__main__":
    main()
