"""alfa-mock-bank: запустить мок API Альфы (uvicorn)."""

from __future__ import annotations

from urllib.parse import urlparse

import uvicorn

from .. import config


def main() -> None:
    url = urlparse(config.bank_url())
    uvicorn.run("alfa_assistant.mock_alfa.app:create_app", factory=True, host=url.hostname or "127.0.0.1", port=url.port or 8000, log_level="warning")


if __name__ == "__main__":
    main()
