"""V3.19 theme radar tests — Task 2."""
from hot_stock_agent.analysis.theme_radar import build_theme_radar, attach_theme_membership


def _stock(rank, code, name, sector="", concepts=None, ths=None):
    return {
        "rank": rank, "ts_code": code, "name": name,
        "sector_name": sector, "concept_tags": concepts or [],
        "ths_reason_tags": ths or [], "total_score": 80 - rank,
    }


def test_generic_top_sector_does_not_become_theme_candidate():
    predictions = [
        _stock(1, "000001.SZ", "A", sector="国家大基金持股", concepts=["融资融券"]),
        _stock(2, "000002.SZ", "B", sector="转融券", concepts=["沪股通"]),
    ]
    radar = build_theme_radar(predictions, top_sector_name="国家大基金持股")
    assert radar["theme_status"] == "主线未确认"
    assert radar["theme_candidates"] == []
    assert any(item["label"] == "国家大基金持股" for item in radar["invalid_theme_labels"])


def test_top10_shared_industry_generates_theme_candidate():
    predictions = [
        _stock(1, "000001.SZ", "A", concepts=["芯片"]),
        _stock(2, "000002.SZ", "B", concepts=["集成电路"]),
        _stock(3, "000003.SZ", "C", concepts=["机器人"]),
        _stock(4, "000004.SZ", "D", concepts=["半导体设备"]),
    ]
    radar = build_theme_radar(predictions, top_sector_name="国家大基金持股")
    assert radar["theme_status"] in ("主线候选", "主线候选未完全确认")
    semi = radar["theme_candidates"][0]
    assert semi["theme_name"] == "半导体"
    assert semi["matched_count"] == 3
    assert semi["is_tradable_theme"] is True
    assert "Top10 中 3 只股票匹配半导体" in semi["evidence"]


def test_attach_theme_membership_keeps_prediction_order():
    predictions = [
        _stock(1, "000001.SZ", "A", concepts=["芯片"]),
        _stock(2, "000002.SZ", "B", concepts=["机器人"]),
    ]
    radar = build_theme_radar(predictions)
    enriched = attach_theme_membership(predictions, radar)
    assert [item["ts_code"] for item in enriched] == ["000001.SZ", "000002.SZ"]
    assert "theme_membership" in enriched[0]
    assert enriched[0]["rank"] == 1
