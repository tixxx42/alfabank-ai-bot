"""Клиент мока API Альфы: эндпоинты из раздела 4 ТЗ, суммы в копейках."""

from __future__ import annotations

import httpx

from .. import config
from ..profiles import default_persona

PAGE = 500


class BankError(RuntimeError):
    """Мок API Альфы недоступен."""


class BankClient:
    def __init__(
        self,
        base_url: str | None = None,
        persona_id: str | None = None,
        client: httpx.Client | None = None,
        timeout: float = 30.0,
    ):
        self.persona_id = persona_id or default_persona()
        self._client = client or httpx.Client(
            base_url=(base_url or config.bank_url()).rstrip("/"), headers={"X-Persona-Id": self.persona_id}, timeout=timeout,
        )
        if client is not None:
            client.headers["X-Persona-Id"] = self.persona_id

    def set_persona(self, persona_id: str) -> None:
        self.persona_id = persona_id
        self._client.headers["X-Persona-Id"] = persona_id

    def _request(self, method: str, path: str, **kwargs) -> dict:
        try:
            response = self._client.request(method, path, **kwargs)
            response.raise_for_status()
            return response.json()
        except httpx.HTTPError as exc:
            raise BankError(f"Мок API Альфы недоступен ({path}): {exc}. Запустите его командой alfa-mock-bank") from exc

    def personas(self) -> dict:
        return self._request("GET", "/demo/personas")

    def operations(self, date_from: str | None = None, date_to: str | None = None, direction: str | None = None,
                   cards: list[str] | None = None, accounts: list[str] | None = None) -> list[dict]:
        """Операции постранично, все за период."""
        params: dict = {"limit": PAGE}
        if date_from:
            params["dateFrom"] = date_from
        if date_to:
            params["dateTo"] = date_to
        if direction:
            params["operationDirection"] = direction
        if cards:
            params["cards[]"] = cards
        if accounts:
            params["accounts[]"] = accounts
        offset, found = 0, []
        while True:
            page = self._request("GET", "/api/pp/v1/operations", params={**params, "offset": offset})["operations"]
            found.extend(page)
            if len(page) < PAGE:
                return found
            offset += PAGE

    def bonus_accounts(self) -> list[dict]:
        return self._request("GET", "/api/pp/v1/bonus-accounts")["loyaltyAccounts"]

    def bonus_account(self, account_number: str) -> dict:
        return self._request("GET", f"/api/pp/v1/bonus-accounts/{account_number}")

    def bonus_transactions(self, start_date: str, end_date: str, references: list[str] | None = None) -> list[dict]:
        return self._request("POST", "/api/pp/v1/bonus-account-transactions",
                             json={"references": references, "startDate": start_date, "endDate": end_date})["transactions"]

    def accounts(self) -> list[dict]:
        return self._request("GET", "/api/pp/v1/accounts")["accounts"]

    def limits(self, card_id: str | None = None) -> dict:
        return self._request("GET", "/api/pp/v1/limits/general", params={"card_id": card_id} if card_id else None)
