"""V3.19 theme taxonomy tests — Task 1."""
from hot_stock_agent.analysis.theme_taxonomy import (
    collect_theme_labels,
    is_generic_theme_label,
    normalize_theme_label,
)


def test_generic_labels_cannot_be_trading_themes():
    labels = ["融资融券", "转融券", "国家大基金持股", "标普道琼斯A股", "沪股通"]
    assert all(is_generic_theme_label(label) for label in labels)


def test_industry_labels_are_kept_as_trading_themes():
    labels = ["半导体", "机器人", "PCB", "液冷服务器", "人工智能"]
    assert not any(is_generic_theme_label(label) for label in labels)


def test_normalize_theme_label_maps_aliases_to_cluster_name():
    assert normalize_theme_label("芯片") == "半导体"
    assert normalize_theme_label("集成电路") == "半导体"
    assert normalize_theme_label("CPO") == "算力"
    assert normalize_theme_label("AI算力") == "算力"


def test_collect_theme_labels_filters_generic_but_keeps_original_reason():
    stock = {
        "sector_name": "国家大基金持股",
        "concept_tags": ["融资融券", "芯片", "集成电路"],
        "ths_reason_tags": ["半导体设备"],
    }
    result = collect_theme_labels(stock)
    assert result["tradable_labels"] == ["半导体"]
    assert {"label": "国家大基金持股", "reason": "泛化背景标签，不作为交易主线"} in result["invalid_labels"]
    assert {"label": "融资融券", "reason": "泛化背景标签，不作为交易主线"} in result["invalid_labels"]
