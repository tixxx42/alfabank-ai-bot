"""Клиент к MCP-серверам магазинов: держит сессии в отдельном потоке и даёт синхронный call()."""

from __future__ import annotations

import asyncio
import json
import sys
import threading
from contextlib import AsyncExitStack

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.types import CallToolResult, TextContent

from .server import STORE_MODULES

START_TIMEOUT = 60.0


class StoreError(RuntimeError):
    """Магазин не ответил или инструмент вернул ошибку."""


class StoreHub:
    """Сессии ко всем магазинам сразу. Поток с событийным циклом нужен один на процесс — например, один на приложение Streamlit."""

    def __init__(self, modules: dict[str, str] | None = None, python: str = sys.executable):
        self._modules = modules or STORE_MODULES
        self._python = python
        self._sessions: dict[str, ClientSession] = {}
        self._loop: asyncio.AbstractEventLoop | None = None
        self._ready = threading.Event()
        self._stop = asyncio.Event()
        self._error: BaseException | None = None
        self._thread = threading.Thread(target=self._run, name="mcp-stores", daemon=True)

    async def _serve(self) -> None:
        self._loop = asyncio.get_running_loop()
        async with AsyncExitStack() as stack:
            for store, module in self._modules.items():
                params = StdioServerParameters(command=self._python, args=["-m", module])
                read, write = await stack.enter_async_context(stdio_client(params))
                session = await stack.enter_async_context(ClientSession(read, write))
                await session.initialize()
                self._sessions[store] = session
            self._ready.set()
            await self._stop.wait()

    def _run(self) -> None:
        try:
            asyncio.run(self._serve())
        except BaseException as exc:  # пробрасываем в start() — там объясним, что не запустилось
            self._error = exc
        finally:
            self._ready.set()

    def start(self) -> None:
        if self._thread.is_alive() or self._ready.is_set():
            return
        self._thread.start()
        if not self._ready.wait(START_TIMEOUT):
            raise StoreError(f"MCP-серверы магазинов не запустились за {START_TIMEOUT:.0f} с")
        if self._error is not None or self._loop is None:
            raise StoreError(f"Не удалось запустить MCP-серверы магазинов: {self._error!r}")

    def call(self, store: str, tool: str, arguments: dict | None = None, timeout: float = 60.0) -> dict | list:
        """Вызвать инструмент магазина и разобрать JSON-ответ."""
        self.start()
        session = self._sessions.get(store)
        if session is None or self._loop is None:
            raise StoreError(f"Магазин «{store}» не подключён")
        try:
            result = asyncio.run_coroutine_threadsafe(session.call_tool(tool, arguments), self._loop).result(timeout)
        except Exception as exc:
            raise StoreError(f"Магазин «{store}» не ответил на {tool}: {exc}") from exc
        if isinstance(result, CallToolResult) and result.is_error:
            raise StoreError(f"Инструмент {tool} магазина «{store}» вернул ошибку: {result.content}")
        block = next((b for b in getattr(result, "content", []) if isinstance(b, TextContent)), None)
        if block is None:
            raise StoreError(f"Пустой ответ {tool} магазина «{store}»")
        return json.loads(block.text)

    def search(self, query: str) -> dict[str, list[dict]]:
        """Поиск сразу во всех магазинах: магазин → найденные товары."""
        return {store: self.call(store, "search_products", {"query": query}) for store in self._modules}

    def close(self) -> None:
        if self._loop is not None and self._thread.is_alive():
            self._loop.call_soon_threadsafe(self._stop.set)
            self._thread.join(timeout=15)

    def __enter__(self) -> "StoreHub":
        self.start()
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()
