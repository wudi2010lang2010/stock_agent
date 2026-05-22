from hot_stock_agent.scripts.run_intraday_check import (
    build_intraday_context_from_premarket,
    build_intraday_markdown,
    merge_premarket_metadata,
)


def _premarket_report_data():
    return {
        "market_context": {
            "top_sector_name": "半导体",
            "market_permission": "只观察",
            "data_basis_date": "20260521",
            "data_basis_label": "上一交易日收盘",
        },
        "short_emotion": {
            "cycle": "分歧",
            "confidence": "高",
            "limit_up_count": 42,
            "limit_down_count": 8,
            "max_ladder": 4,
            "advance_rate": 0.36,
            "blow_up_rate": 0.18,
            "high_position_feedback": "高位分歧",
            "money_loss_effect": "强",
            "theme_persistence": "半导体延续观察",
            "missing_fields": [],
            "basis_date": "20260521",
            "source": "上一交易日收盘",
            "emotion_supported": "谨慎",
        },
        "theme_radar": {
            "theme_status": "主线候选",
            "theme_candidates": [
                {
                    "theme_name": "半导体",
                    "status": "候选",
                    "confidence": "中",
                    "matched_count": 3,
                    "matched_stocks": ["000001.SZ", "000002.SZ", "000003.SZ"],
                    "evidence": ["Top10 中 3 只股票匹配半导体"],
                }
            ],
        },
        "turnover_leader_context": {
            "conclusion": "高低切倾向",
            "data_status": "available",
        },
        "rotation_radar": {
            "rotation_status": "存在切换迹象",
            "rotation_candidates": [
                {
                    "type": "同主线高低切",
                    "from_theme": "半导体高位核心",
                    "to_theme": "半导体低位补涨",
                    "confidence": "中",
                }
            ],
            "forbidden_actions": ["主线未确认时不追高"],
            "warnings": ["切换候选只代表观察方向，不代表开仓信号"],
        },
    }


def test_merge_premarket_metadata_keeps_v319_execution_and_theme_fields():
    realtime = {
        "ts_code": "000001.SZ",
        "name": "测试股",
        "close": 12.3,
        "pct_chg": 2.1,
        "amount": 120000000,
        "turnover_rate": 4.2,
        "volume_ratio": 1.3,
    }
    premarket = {
        "rank": 1,
        "theme_membership": {"matched_themes": ["半导体"], "is_in_candidate_theme": True},
        "personal_filter": {"tradable": True, "max_affordable_lots": 5},
        "execution_downgrade_reasons": ["市场许可不足"],
        "funnel_checks": {"market_allowed": "低仓通过"},
    }

    result = merge_premarket_metadata(realtime, premarket)

    assert result["close"] == 12.3
    assert result["theme_membership"]["matched_themes"] == ["半导体"]
    assert result["personal_filter"]["max_affordable_lots"] == 5
    assert result["execution_downgrade_reasons"] == ["市场许可不足"]
    assert result["funnel_checks"]["market_allowed"] == "低仓通过"


def test_build_intraday_context_from_premarket_keeps_report_level_context():
    context = build_intraday_context_from_premarket(_premarket_report_data())

    assert context["market_context"]["top_sector_name"] == "半导体"
    assert context["short_emotion"]["limit_up_count"] == 42
    assert context["theme_radar"]["theme_candidates"][0]["theme_name"] == "半导体"
    assert context["rotation_radar"]["rotation_status"] in ("存在切换迹象", "暂无明确切换迹象")
    assert context["context_source"] == "盘前报告基准"


def test_intraday_markdown_uses_premarket_context_without_faking_realtime_emotion():
    indices = {
        "000001.SH": {"ts_code": "000001.SH", "name": "上证指数", "close": 4100.0, "pct_chg": 0.3},
        "399006.SZ": {"ts_code": "399006.SZ", "name": "创业板指", "close": 3880.0, "pct_chg": 0.8},
    }
    stocks = [
        {
            "ts_code": "000001.SZ",
            "name": "测试股A",
            "close": 12.3,
            "pct_chg": 3.2,
            "amount": 220000000,
            "turnover_rate": 5.2,
            "volume_ratio": 1.6,
            "sector_name": "半导体",
            "concept_tags": ["芯片"],
            "dimensions": {"technical": 76, "capital_flow": 72},
            "risk_level": "中",
            "theme_membership": {"matched_themes": ["半导体"], "is_in_candidate_theme": True},
        }
    ]
    context = build_intraday_context_from_premarket(_premarket_report_data())

    markdown = build_intraday_markdown(
        "20260522",
        "1000",
        indices,
        stocks,
        premarket_context=context,
    )

    assert "## 字段口径说明" in markdown
    assert "盘中实时字段：指数、个股现价、涨跌幅、成交额、换手率、量比" in markdown
    assert "盘前基准字段：市场环境、短线情绪、主线候选簇、昨日成交额核心承接、主线切换雷达" in markdown
    assert "## 盘前主线候选延续" in markdown
    assert "半导体" in markdown
    assert "测试股A" in markdown
    assert "## 主线切换雷达" in markdown
    assert any(kw in markdown for kw in ["存在切换迹象", "暂无明确切换迹象"])
    assert "涨停家数：42" in markdown
    assert "缺失字段：无" in markdown
    assert "不是盘中实时重算" in markdown
