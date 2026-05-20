"""Structured short-term sentiment snapshot helpers."""
from __future__ import annotations

from typing import Any


FIELDS = [
    "limit_up_count",
    "limit_down_count",
    "max_ladder",
    "advance_rate",
    "blow_up_rate",
    "high_position_feedback",
    "money_loss_effect",
    "theme_persistence",
]


def build_short_emotion_snapshot(
    cycle_state: dict[str, Any],
    market_context: Any,
    basis_date: str = "",
    source: str = "",
) -> dict[str, Any]:
    missing = [
        field
        for field in FIELDS
        if _field_missing(market_context, field)
    ]
    confidence = "高" if not missing else "中" if len(missing) <= 3 else "低"
    if not basis_date:
        basis_date = _get_value(market_context, "data_basis_date", "")
    if not source:
        source = _get_value(market_context, "data_basis_label", "上一交易日收盘")
    limit_stats_avail = bool(_get_value(market_context, "limit_stats_available", True))
    emotion_supported = _compute_emotion_supported(cycle_state, limit_stats_avail)
    raw_cycle = cycle_state.get("cycle", "混沌")
    limit_up = _value_or_null(market_context, "limit_up_count")
    max_ladder = _value_or_null(market_context, "max_ladder")
    money_loss = _get_value(market_context, "money_loss_effect", "")
    def_mode = bool(cycle_state.get("defense_mode", False))
    computed_cycle = _compute_cycle_label(raw_cycle, limit_up, max_ladder, money_loss, def_mode, limit_stats_avail)
    return {
        "cycle": computed_cycle,
        "defense_mode": bool(cycle_state.get("defense_mode", False)),
        "limit_up_count": _value_or_null(market_context, "limit_up_count"),
        "limit_down_count": _value_or_null(market_context, "limit_down_count"),
        "max_ladder": _value_or_null(market_context, "max_ladder"),
        "advance_rate": _get_value(market_context, "advance_rate", 0.0),
        "blow_up_rate": _get_value(market_context, "blow_up_rate", 0.0),
        "high_position_feedback": _get_value(market_context, "high_position_feedback", "待完善"),
        "money_loss_effect": _get_value(market_context, "money_loss_effect", "待完善"),
        "theme_persistence": _get_value(market_context, "theme_persistence", "待完善"),
        "confidence": confidence,
        "missing_fields": missing,
        "basis_date": basis_date,
        "source": source,
        "emotion_supported": emotion_supported,
    }


def _get_value(source: Any, field: str, default: Any = None) -> Any:
    if isinstance(source, dict):
        return source.get(field, default)
    return getattr(source, field, default)


def _field_missing(source: Any, field: str) -> bool:
    value = _get_value(source, field)
    if value in (None, ""):
        return True
    if field in {"limit_up_count", "limit_down_count", "max_ladder", "blow_up_rate"}:
        return not bool(_get_value(source, "limit_stats_available", True))
    if field in {"advance_rate", "money_loss_effect"}:
        return not (
            bool(_get_value(source, "breadth_available", True))
            or bool(_get_value(source, "limit_stats_available", True))
        )
    if field == "theme_persistence":
        return not bool(_get_value(source, "sector_available", True))
    if field == "high_position_feedback":
        return not bool(_get_value(source, "limit_stats_available", True))
    return False


def _compute_cycle_label(top_cycle: str, limit_up: int | None = 0, max_ladder: int | None = 0,
                         money_loss: str = "", defense_mode: bool = False,
                         limit_stats_avail: bool = True) -> str:
    if not limit_stats_avail:
        return "待确认"
    lu = limit_up or 0
    ml = max_ladder or 0
    if lu >= 80 and ml >= 4:
        return "高潮后谨慎" if money_loss in ("强", "中") else "主升"
    if lu >= 50 and ml >= 3:
        return "高位分歧" if (money_loss in ("强", "中") or defense_mode) else "主升"
    if lu >= 30 and ml >= 2:
        return "分歧" if money_loss == "强" else "修复"
    if lu >= 10:
        return "启动"
    if top_cycle in ("冰点", "退潮"):
        return top_cycle
    return "混沌"


def _compute_emotion_supported(cycle_state: dict, limit_stats_available: bool) -> str:
    if not limit_stats_available:
        return "不判定"
    cycle = cycle_state.get("cycle", "混沌")
    if cycle in ("冰点", "退潮", "分歧"):
        return "谨慎"
    return "通过"


def _value_or_null(source: Any, field: str, available_field: str = "limit_stats_available"):
    available = bool(_get_value(source, available_field, True))
    val = _get_value(source, field, 0)
    if not available and field in {"limit_up_count", "limit_down_count", "max_ladder"}:
        return None
    return val
