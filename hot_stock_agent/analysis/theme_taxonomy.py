"""V3.19 theme taxonomy — generic label filtering and theme normalization."""
from __future__ import annotations

GENERIC_THEME_LABELS = {
    "融资融券",
    "转融券",
    "融券标的",
    "融资标的股",
    "标普道琼斯A股",
    "沪股通",
    "深股通",
    "MSCI概念",
    "富时罗素",
    "国家大基金持股",
    "指数成分",
    "机构重仓",
    "证金持股",
}

THEME_ALIASES = {
    "芯片": "半导体",
    "集成电路": "半导体",
    "半导体设备": "半导体",
    "先进封装": "半导体",
    "光刻胶": "半导体",
    "存储芯片": "半导体",
    "CPO": "算力",
    "AI算力": "算力",
    "算力租赁": "算力",
    "液冷服务器": "液冷",
    "PCB概念": "PCB",
}


def is_generic_theme_label(label: str) -> bool:
    return str(label or "").strip() in GENERIC_THEME_LABELS


def normalize_theme_label(label: str) -> str:
    cleaned = str(label or "").strip()
    return THEME_ALIASES.get(cleaned, cleaned)


def _iter_stock_labels(stock: dict):
    sector_name = stock.get("sector_name")
    if sector_name:
        yield sector_name
    for key in ("concept_tags", "ths_reason_tags"):
        values = stock.get(key) or []
        if isinstance(values, str):
            values = [values]
        for value in values:
            if value:
                yield value


def collect_theme_labels(stock: dict) -> dict:
    tradable = []
    invalid = []
    for raw in _iter_stock_labels(stock):
        label = str(raw).strip()
        if not label:
            continue
        if is_generic_theme_label(label):
            item = {"label": label, "reason": "泛化背景标签，不作为交易主线"}
            if item not in invalid:
                invalid.append(item)
            continue
        normalized = normalize_theme_label(label)
        if normalized and normalized not in tradable:
            tradable.append(normalized)
    return {"tradable_labels": tradable, "invalid_labels": invalid}
