import pandas as pd

from hot_stock_agent.context.overnight_context import (
    apply_layer3_news_to_context,
    build_empty_overnight_context,
    enrich_overnight_context_from_collectors,
    summarize_market_review,
)


def test_empty_overnight_context_has_required_shape():
    ctx = build_empty_overnight_context("20260515", "20260514")

    assert ctx["trade_date"] == "20260515"
    assert ctx["prev_trade_date"] == "20260514"
    assert ctx["data_quality"]["news_available"] is False
    assert ctx["data_quality"]["review_available"] is False
    assert ctx["themes"] == []
    assert ctx["news_items"] == []
    assert ctx["market_review"]["market_regime"] == "未知"


def test_summarize_market_review_counts_limit_and_themes():
    limit_df = pd.DataFrame([
        {"ts_code": "000001.SZ", "limit": "U", "limit_times": 2},
        {"ts_code": "000002.SZ", "limit": "U", "limit_times": 1},
        {"ts_code": "000003.SZ", "limit": "D", "limit_times": 0},
    ])
    concept_detail = pd.DataFrame([
        {"ts_code": "000001.SZ", "concept_name": "存储芯片"},
        {"ts_code": "000002.SZ", "concept_name": "存储芯片"},
        {"ts_code": "000003.SZ", "concept_name": "贵金属"},
    ])

    review = summarize_market_review(limit_df, concept_detail)

    assert review["limit_up_count"] == 2
    assert review["limit_down_count"] == 1
    assert review["max_ladder"] == 2
    assert review["strong_themes"][0]["theme_name"] == "存储芯片"
    assert review["market_regime"] in {"进攻", "均衡", "防守"}


def test_enrich_overnight_context_from_collectors_builds_themes(monkeypatch):
    monkeypatch.setattr(
        "hot_stock_agent.utils.iwencai_client.get_limit_up_candidates",
        lambda _: None,
    )
    ctx = build_empty_overnight_context("20260515", "20260514")
    limit_df = pd.DataFrame([
        {"ts_code": "000001.SZ", "limit": "U", "limit_times": 2},
        {"ts_code": "000002.SZ", "limit": "U", "limit_times": 1},
    ])
    concept_detail = pd.DataFrame([
        {"ts_code": "000001.SZ", "concept_name": "存储芯片"},
        {"ts_code": "000002.SZ", "concept_name": "存储芯片"},
    ])
    collector_results = {
        "popularity": {"limit_list": limit_df},
        "concept": {"concept_detail": concept_detail},
    }

    enriched = enrich_overnight_context_from_collectors(ctx, collector_results)

    assert enriched["data_quality"]["review_available"] is True
    assert enriched["data_quality"]["theme_mapping_available"] is True
    assert enriched["themes"][0]["theme_name"] == "存储芯片"
    assert enriched["themes"][0]["related_stocks"] == ["000001.SZ", "000002.SZ"]


def test_apply_layer3_news_to_context_maps_theme_and_stock_risk(monkeypatch):
    from hot_stock_agent.context import overnight_context

    def fake_fetch_layer3_news(stock_codes, global_limit=30, stock_limit=3, cutoff_time=None):
        return {
            "all_news": [
                {
                    "source_type": "cls_flash",
                    "title": "存储芯片板块迎来政策利好",
                    "summary": "存储芯片产业链受到关注",
                    "source": "财联社",
                    "published_at": "2026-05-15 08:00:00",
                    "url": "",
                },
                {
                    "source_type": "stock_news",
                    "ts_code": "000001.SZ",
                    "title": "测试股份：不涉及应披露而未披露的重大事项",
                    "summary": "公司提示交易异常波动风险",
                    "source": "东方财富",
                    "published_at": "2026-05-14 18:00:00",
                    "url": "https://example.com",
                },
            ],
            "data_quality": {
                "cls_available": True,
                "eastmoney_global_available": False,
                "stock_news_available": True,
            },
        }

    monkeypatch.setattr("hot_stock_agent.utils.news_client.fetch_layer3_news", fake_fetch_layer3_news)
    ctx = {
        "themes": [{"theme_name": "存储芯片", "strength": 0.5, "freshness": 0.5, "reason": "昨日强势。"}],
        "data_quality": {},
    }

    result = apply_layer3_news_to_context(ctx, ["000001.SZ"])

    assert result["data_quality"]["news_available"] is True
    assert result["themes"][0]["news_items"][0]["source"] == "财联社"
    assert result["themes"][0]["strength"] > 0.5
    assert result["stock_news_risks"]["000001.SZ"][0]["risk"] in {"交易异常波动", "无重大事项支撑"}
