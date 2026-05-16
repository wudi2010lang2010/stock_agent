from hot_stock_agent.agents.processors.signal_processor import apply_context_scores


def test_apply_context_scores_adds_positive_and_penalty_fields():
    scores = {
        "300001.SZ": {"raw": {}, "risk_flags": [], "data_quality": {}},
        "300002.SZ": {"raw": {}, "risk_flags": [], "data_quality": {}},
    }
    context = {
        "themes": [
            {
                "theme_name": "存储芯片",
                "strength": 0.9,
                "continuation": 0.8,
                "crowding_risk": 0.2,
                "related_stocks": ["300001.SZ"],
                "reason": "隔夜利好叠加昨日强势。",
            },
            {
                "theme_name": "贵金属",
                "strength": 0.3,
                "continuation": 0.1,
                "crowding_risk": 0.9,
                "related_stocks": ["300002.SZ"],
                "reason": "昨日高潮后早盘走弱。",
            },
        ]
    }

    apply_context_scores(scores, context)

    assert scores["300001.SZ"]["raw"]["news_catalyst_score"] > 0
    assert scores["300001.SZ"]["raw"]["sector_continuation_score"] > 0
    assert scores["300002.SZ"]["raw"]["theme_crowding_penalty"] > 0
    assert "题材拥挤" in scores["300002.SZ"]["risk_flags"]


def test_apply_context_scores_adds_stock_news_risk_penalty():
    scores = {
        "300001.SZ": {"raw": {}, "risk_flags": [], "data_quality": {}},
    }
    context = {
        "stock_news_risks": {
            "300001.SZ": [
                {"risk": "交易异常波动", "title": "测试股份交易异常波动"},
                {"risk": "无重大事项支撑", "title": "不涉及应披露重大事项"},
            ]
        }
    }

    apply_context_scores(scores, context)

    assert scores["300001.SZ"]["raw"]["event_risk_penalty"] == 8.0
    assert "交易异常波动" in scores["300001.SZ"]["risk_flags"]
    assert "无重大事项支撑" in scores["300001.SZ"]["risk_flags"]
