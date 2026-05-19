"""Lightweight market-sector to stock-theme matching."""
from __future__ import annotations

import re
from typing import Any

from hot_stock_agent.reports.theme_filter import filter_theme_tags

THEME_ALIASES: list[frozenset[str]] = [
    frozenset({"云办公", "在线办公", "远程办公", "协同办公"}),
    frozenset({"AI算力", "算力租赁", "液冷服务器", "数据中心"}),
    frozenset({"机器人", "机器人概念", "智能制造"}),
]


def _resolve_theme_alias(theme: str) -> frozenset[str] | None:
    for group in THEME_ALIASES:
        if theme in group:
            return group
    return None


def _themes_share_alias(a: str, b: str) -> bool:
    group_a = _resolve_theme_alias(a)
    if group_a and b in group_a:
        return True
    group_b = _resolve_theme_alias(b)
    if group_b and a in group_b:
        return True
    if group_a and group_b and (group_a == group_b or not group_a.isdisjoint(group_b)):
        return True
    return False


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


def classify_sector_membership(stock: dict[str, Any], top_sector: str) -> dict[str, Any]:
    if not top_sector:
        return {"status": "unknown", "label": "无主线板块", "reason": "缺少市场主线板块"}

    sector_name = str(stock.get("sector_name") or "").strip()
    if sector_name:
        if sector_name == top_sector or top_sector in sector_name or sector_name in top_sector:
            return {"status": "main_sector", "label": "主线候选",
                    "reason": f"个股板块 {sector_name} 与主线 {top_sector} 直接匹配"}
        if _themes_share_alias(sector_name, top_sector):
            return {"status": "main_sector", "label": "主线候选",
                    "reason": f"个股板块 {sector_name} 与主线 {top_sector} 语义别名匹配"}

    concept_tags = filter_theme_tags(stock.get("concept_tags") or [])
    for tag in concept_tags:
        tag_text = str(tag).strip()
        if not tag_text:
            continue
        if tag_text == top_sector or tag_text in top_sector or top_sector in tag_text:
            return {"status": "main_sector", "label": "主线候选",
                    "reason": f"题材标签 {tag_text} 与主线 {top_sector} 直接匹配"}
        if _themes_share_alias(tag_text, top_sector):
            return {"status": "main_sector", "label": "主线候选",
                    "reason": f"题材标签 {tag_text} 与主线 {top_sector} 语义别名匹配"}

    for tag in concept_tags:
        tag_text = str(tag).strip()
        if tag_text and _has_keyword_overlap(top_sector, tag_text):
            return {"status": "related_sector", "label": "套利候选",
                    "reason": f"题材标签 {tag_text} 与主线 {top_sector} 关键词交集"}

    return {"status": "unrelated", "label": "非主线候选",
            "reason": f"个股题材与主线 {top_sector} 无直接关联"}


def get_excluded_theme_tags(concept_tags: list[str]) -> list[str]:
    from hot_stock_agent.reports.theme_filter import is_excluded_theme
    if not concept_tags:
        return []
    return [t for t in concept_tags if is_excluded_theme(t)]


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
