"""Theme blacklist: exclude generic/index/attribute tags from sector confirmation and entry conditions."""
from __future__ import annotations

THEME_EXCLUDE_TAGS: set[str] = {
    "转融券标的",
    "融资融券",
    "融资标的股",
    "融券标的股",
    "沪股通",
    "深股通",
    "沪股通标的",
    "深股通标的",
    "陆股通标的",
    "标普道琼斯A股",
    "MSCI",
    "MSCI概念",
    "商誉减值",
    "机构重仓",
    "富时罗素",
    "转融通",
    "同花顺中证100",
    "同花顺漂亮100",
}


def is_excluded_theme(tag: str) -> bool:
    tag_text = str(tag).strip()
    return tag_text in THEME_EXCLUDE_TAGS


def filter_theme_tags(tags: list[str]) -> list[str]:
    if not tags:
        return []
    return [t for t in tags if not is_excluded_theme(t)]
