"""MCP-сервер магазина: четыре инструмента — поиск, акции, доставка и сборка корзины.

В Python MCP SDK 2.x класс называется MCPServer (раньше — FastMCP), инструменты те же.
Ответы — JSON в копейках, как в каталоге из ТЗ (раздел 4.7).
"""

from __future__ import annotations

import json

from mcp.server.mcpserver import MCPServer

from ..generator.catalogs import STORE_NAMES, load_or_generate_stores
from . import catalog

STORE_MODULES = {store: f"alfa_assistant.stores.{store}" for store in STORE_NAMES}


def build_server(store: str) -> MCPServer:
    catalog_data = load_or_generate_stores()[store]

    server = MCPServer(
        f"store-{store}",
        title=f"Мок магазина «{catalog_data['display_name']}»",
        instructions="Мок магазина для демо ассистента: каталог, акции, доставка, сборка корзины. Данные вымышленные.",
    )

    @server.tool()
    def search_products(query: str) -> str:
        """Найти товары по запросу: например «молоко», «хлеб», «кола»."""
        return json.dumps(catalog.search_products(catalog_data, query), ensure_ascii=False)

    @server.tool()
    def get_promotions() -> str:
        """Акции, которые действуют сейчас."""
        return json.dumps(catalog.active_promotions(catalog_data), ensure_ascii=False)

    @server.tool()
    def get_delivery_options() -> str:
        """Доставка: стоимость, от какой суммы бесплатно, минимальный заказ, ближайший слот."""
        return json.dumps(catalog.delivery_options(catalog_data), ensure_ascii=False)

    @server.tool()
    def build_cart(items: list[dict]) -> str:
        """Собрать корзину. items: [{product_id, qty}] — и вернуть цены, скидки, доставку и итог."""
        return json.dumps(catalog.build_cart(catalog_data, items), ensure_ascii=False)

    return server


def run(store: str) -> None:
    build_server(store).run(transport="stdio")
