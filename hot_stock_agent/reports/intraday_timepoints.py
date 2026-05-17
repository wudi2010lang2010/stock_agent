"""Standard intraday checkpoint labels."""
from __future__ import annotations


STANDARD_TIMEPOINTS = {
    "0930": "开盘检查",
    "1030": "上午确认",
    "1330": "下午再确认",
    "1430": "尾盘风险和隔夜决策",
}


def normalize_timepoint(value: str) -> str:
    return str(value).replace(":", "").zfill(4)


def is_standard_timepoint(value: str) -> bool:
    return normalize_timepoint(value) in STANDARD_TIMEPOINTS


def get_timepoint_label(value: str) -> str:
    return STANDARD_TIMEPOINTS.get(normalize_timepoint(value), "自定义盘中检查")


def previous_standard_time(value: str) -> str | None:
    current = normalize_timepoint(value)
    keys = list(STANDARD_TIMEPOINTS)
    if current not in keys:
        return None
    idx = keys.index(current)
    return keys[idx - 1] if idx > 0 else None
