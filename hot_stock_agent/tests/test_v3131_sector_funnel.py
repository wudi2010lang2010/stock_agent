from hot_stock_agent.reports.funnel_checks import build_funnel_checks
from hot_stock_agent.reports.sector_matcher import match_sector_theme


def test_sector_matcher_passes_direct_sector_match():
    result = match_sector_theme(
        {"top_sector_name": "人工智能"},
        {"sector_name": "人工智能"},
    )

    assert result["status"] == "通过"
    assert "直接匹配" in result["reason"]


def test_sector_matcher_marks_related_reason_as_cautious():
    result = match_sector_theme(
        {"top_sector_name": "AI手机"},
        {"reason_short": "端侧AI放量，消费电子走强"},
    )

    assert result["status"] == "谨慎"
    assert "题材相关" in result["reason"]


def test_sector_matcher_marks_missing_stock_theme_as_pending():
    result = match_sector_theme(
        {"top_sector_name": "科创次新股"},
        {},
    )

    assert result["status"] == "待完善"
    assert "缺少个股题材" in result["reason"]


def test_funnel_checks_uses_sector_matcher_reason():
    stock = {
        "sector_name": "人工智能",
        "dimensions": {"technical": 80, "capital_flow": 75},
        "risk_level": "低",
    }
    result = build_funnel_checks(
        stock,
        {"sentiment": "偏强", "top_sector_name": "人工智能"},
        {"cycle": "启动"},
    )

    assert result["sector_confirmed"] == "通过"
    assert "板块通过" in result["summary"]


def test_funnel_checks_uses_intraday_price_volume_when_dimension_scores_missing():
    stock = {
        "sector_name": "机器人",
        "pct_chg": 6.2,
        "amount": 1_500_000_000,
        "turnover_rate": 12.5,
        "volume_ratio": 2.2,
        "risk_level": "低",
    }

    result = build_funnel_checks(
        stock,
        {"sentiment": "偏强", "top_sector_name": "机器人"},
        {"cycle": "启动"},
    )

    assert result["technical_trigger"] == "通过"
    assert result["capital_confirmed"] == "通过"
    assert "technical_trigger" not in result["summary"]
    assert "capital_confirmed" not in result["summary"]
