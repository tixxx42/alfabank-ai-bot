"""Расчётный движок: детерминированные расчёты денег. LLM их не делает — только вызывает."""

from .best_card import best_card, card_rows
from .baskets import compare_baskets
from .cashback import Accrual, AccruedState, accrue, is_earning_op, loyalty_field, match_category, preview, replay
from .categories import recommend
from .fees import calc_fee, check_fee, limits_payload, month_usage
from .summary import build_detail, summarize

__all__ = [
    "Accrual", "AccruedState", "accrue", "is_earning_op", "loyalty_field", "match_category", "preview", "replay",
    "best_card", "card_rows", "compare_baskets", "recommend", "calc_fee", "check_fee", "limits_payload",
    "month_usage", "build_detail", "summarize",
]
