from hot_stock_agent.context.short_emotion import build_short_emotion_snapshot


def test_build_short_emotion_snapshot_marks_missing_fields():
    snapshot = build_short_emotion_snapshot({"cycle": "冰点", "defense_mode": True}, market_context={})

    # V3.17: cycle computed from data; empty ctx gives 0/0/0 stats → falls to raw cycle
    assert snapshot["cycle"] in ("冰点", "待确认", "混沌")
    assert snapshot["confidence"] == "低"
    assert "limit_up_count" in snapshot["missing_fields"]
    assert "blow_up_rate" in snapshot["missing_fields"]


def test_build_short_emotion_snapshot_uses_available_fields():
    snapshot = build_short_emotion_snapshot(
        {"cycle": "启动", "defense_mode": False},
        {
            "limit_up_count": 80,
            "limit_down_count": 5,
            "max_ladder": 4,
            "advance_rate": 0.45,
            "blow_up_rate": 0.18,
            "high_position_feedback": "高位股修复",
            "money_loss_effect": "弱",
            "theme_persistence": "人工智能连续走强",
            "limit_stats_available": True,
        },
    )

    # V3.17: cycle computed from data: 80 ups + 4 ladder → 主升
    assert snapshot["cycle"] == "主升"
    assert snapshot["confidence"] == "高"
    assert snapshot["missing_fields"] == []
