"""Lightweight market-sector to stock-theme matching."""
from __future__ import annotations

import re
from typing import Any


def match_sector_theme(market: dict[str, Any], stock: dict[str, Any]) -> dict[str, str]:
    top_sector = str(market.get("top_sector_name") or "").strip()
    if not top_sector:
        return {"status": "待完善", "reason": "缺少市场主线板块"}

    stock_theme_text = _stock_theme_text(stock)
    if not stock_theme_text:
        return {"status": "待完善", "reason": "缺少个股题材或板块"}

    sector = str(stock.get("sector_name") or "").strip()
    if sector and (sector == top_sector or top_sector in sector or sector in top_sector):
        return {"status": "通过", "reason": f"{sector} 与 {top_sector} 直接匹配"}

    if _has_keyword_overlap(top_sector, stock_theme_text):
        return {"status": "谨慎", "reason": f"题材相关：{top_sector} 与个股题材存在关键词交集"}

    return {"status": "谨慎", "reason": f"个股题材与 {top_sector} 未直接匹配"}


def _stock_theme_text(stock: dict[str, Any]) -> str:
    parts = []
    for key in ("sector_name", "tag", "reason_short"):
        value = stock.get(key)
        if value:
            parts.append(str(value))
    concept_tags = stock.get("concept_tags") or stock.get("concepts") or []
    if isinstance(concept_tags, (list, tuple)):
        parts.extend(str(item) for item in concept_tags if item)
    elif concept_tags:
        parts.append(str(concept_tags))
    return " ".join(parts)


def _has_keyword_overlap(top_sector: str, stock_theme_text: str) -> bool:
    sector_keywords = set(_keywords(top_sector))
    stock_keywords = set(_keywords(stock_theme_text))
    return bool(sector_keywords & stock_keywords)


def _keywords(text: str) -> list[str]:
    raw = re.findall(r"[A-Za-z]+|[\u4e00-\u9fff]{2,}", text)
    keywords = []
    for item in raw:
        upper = item.upper()
        if upper in {"AI", "AIGC"}:
            keywords.append(upper)
        elif len(item) >= 2:
            keywords.append(item)
    return keywords
