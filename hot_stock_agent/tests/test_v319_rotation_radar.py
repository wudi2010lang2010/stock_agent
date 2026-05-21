"""V3.19 rotation radar tests — Task 4."""
from hot_stock_agent.analysis.rotation_radar import build_rotation_radar


def test_rotation_radar_outputs_forbidden_actions_when_theme_unconfirmed():
    theme_radar = {"theme_status": "主线未确认", "theme_candidates": []}
    turnover = {"conclusion": "数据不足", "data_status": "missing"}
    result = build_rotation_radar(theme_radar, turnover, market_permission="只观察")
    assert result["rotation_status"] == "主线未确认，暂不推演进攻切换"
    assert "主线未确认时不追高" in result["forbidden_actions"]
    assert result["rotation_candidates"] == []


def test_high_low_rotation_when_core_weak_and_candidate_theme_exists():
    theme_radar = {
        "theme_status": "主线候选",
        "theme_candidates": [
            {"theme_name": "半导体", "score": 63, "confidence": "中", "status": "候选"}
        ],
    }
    turnover = {"conclusion": "高低切倾向", "data_status": "available"}
    result = build_rotation_radar(theme_radar, turnover, market_permission="低仓试错")
    assert result["rotation_status"] == "存在切换迹象"
    assert result["rotation_candidates"][0]["type"] == "同主线高低切"
    assert result["rotation_candidates"][0]["confidence"] == "中"
    assert "切换候选只代表观察方向，不代表开仓信号" in result["warnings"]
