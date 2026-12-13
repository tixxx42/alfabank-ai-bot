"""Профиль карт пользователя (user_cards.json) и список персон демо."""

from __future__ import annotations

import json

from . import config
from .domain import UserProfile
from .generator.personas import PERSONAS


def list_personas() -> list[dict]:
    return [{"id": p.id, "title": p.title, "description": p.description} for p in PERSONAS]


def default_persona() -> str:
    return config.default_persona() or PERSONAS[0].id


def load_profile(persona_id: str) -> UserProfile:
    path = config.PERSONA_DIR / persona_id / "user_cards.json"
    return UserProfile.model_validate(json.loads(path.read_text(encoding="utf-8")))
