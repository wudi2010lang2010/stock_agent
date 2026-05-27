from hot_stock_agent.services.dragon_identifier import DragonIdentifier


def _make_snapshots(*items):
    return [
        {
            "snapshot_id": f"snap_{i}",
            "code": item.get("code", f"00000{i}.SZ"),
            "name": item.get("name", f"测试股{i}"),
            "layer": item.get("layer", "A"),
            "total_score": item.get("total_score", 80.0),
            "first_score": item.get("first_score", 75.0),
            "candidate_bucket": item.get("candidate_bucket", "core_1_3"),
            "sector": item.get("sector", "机器人"),
            "theme": item.get("theme", "机器人概念"),
            "score_details_json": item.get("score_details_json", "{}"),
        }
        for i, item in enumerate(items)
    ]


def test_emotion_dragon():
    snapshots = _make_snapshots(
        {"layer": "A", "candidate_bucket": "core_1_3", "first_score": 82.0, "sector": "机器人"},
    )
    result = DragonIdentifier().identify(snapshots)
    assert result[0]["dragon_type"] == "情绪龙头"
    assert result[0]["dragon_confidence"] > 50
    assert len(result[0]["dragon_reason"]) > 0
    assert len(result[0]["dragon_verify"]) > 0


def test_capacity_dragon():
    snapshots = _make_snapshots(
        {"layer": "B", "candidate_bucket": "backup_4_10", "total_score": 85.0, "sector": "算力"},
    )
    result = DragonIdentifier().identify(snapshots)
    assert result[0]["dragon_type"] == "容量龙头"
    assert result[0]["dragon_confidence"] > 40


def test_trend_dragon():
    snapshots = _make_snapshots(
        {"layer": "C", "candidate_bucket": "backup_4_10", "total_score": 72.0, "sector": "新能源"},
    )
    result = DragonIdentifier().identify(snapshots)
    assert result[0]["dragon_type"] == "趋势龙头"
    assert result[0]["dragon_confidence"] > 30


def test_no_dragon_feature():
    snapshots = _make_snapshots(
        {"layer": "D", "candidate_bucket": "watch_11_20", "total_score": 30.0, "first_score": 20.0, "sector": ""},
    )
    result = DragonIdentifier().identify(snapshots)
    assert result[0]["dragon_type"] == "暂无"
    assert result[0]["dragon_confidence"] == 0


def test_empty_input():
    result = DragonIdentifier().identify([])
    assert result == []


def test_b_layer_no_sector_not_capacity_dragon():
    snapshots = _make_snapshots(
        {"layer": "B", "candidate_bucket": "backup_4_10", "total_score": 80.0, "sector": ""},
    )
    result = DragonIdentifier().identify(snapshots)
    assert result[0]["dragon_type"] != "容量龙头"


def test_backup_dragon_with_core_in_same_sector():
    snapshots = _make_snapshots(
        {"layer": "A", "candidate_bucket": "core_1_3", "first_score": 55.0, "total_score": 62.0, "sector": "光伏"},
        {"layer": "C", "candidate_bucket": "backup_4_10", "total_score": 55.0, "sector": "光伏"},
    )
    result = DragonIdentifier().identify(snapshots)
    assert result[1]["dragon_type"] == "补涨龙头"


def test_b_layer_not_top_scorer_falls_to_trend():
    snapshots = _make_snapshots(
        {"layer": "B", "candidate_bucket": "backup_4_10", "total_score": 60.0, "sector": "算力"},
        {"layer": "B", "candidate_bucket": "backup_4_10", "total_score": 75.0, "sector": "算力"},
    )
    result = DragonIdentifier().identify(snapshots)
    assert result[0]["dragon_type"] in ("趋势龙头", "暂无")


def test_confidence_in_range():
    snapshots = _make_snapshots(
        {"layer": "A", "candidate_bucket": "core_1_3", "first_score": 65.0, "sector": "半导体"},
        {"layer": "B", "candidate_bucket": "backup_4_10", "total_score": 80.0, "sector": "半导体"},
    )
    result = DragonIdentifier().identify(snapshots)
    for s in result:
        assert 0 <= s["dragon_confidence"] <= 100
