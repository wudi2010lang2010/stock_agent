import json

from hot_stock_agent.reports.quality_report import build_quality_report, write_quality_report


def test_write_quality_report_creates_json_and_markdown(tmp_path, monkeypatch):
    monkeypatch.setattr(
        "hot_stock_agent.reports.quality_report.concept_detail_path",
        lambda code: tmp_path / "concept_detail" / f"{code}.json",
    )

    candidate_result = {"candidates": ["000001.SZ", "000002.SZ"]}
    overnight_context = {"refine_pool": {"refine_pool_size": 1, "reasons_by_code": {"000001.SZ": ["粗排Top40"]}}}
    predictions = [
        {
            "rank": 1,
            "ts_code": "000001.SZ",
            "name": "测试股份",
            "total_score": 66.6,
            "dimensions": {"concept": 20},
            "data_quality": {"concept": "reason_only", "technical": "available"},
            "risk_level": "中",
            "risk_flags": ["换手异常"],
            "raw": {"ths_reason": "人工智能+机器人"},
        }
    ]

    report = write_quality_report(
        tmp_path,
        trade_date="20260515",
        stage_timings={"total": 12.3, "collectors": 3.2},
        candidate_result=candidate_result,
        collector_results={"concept": {"concept_detail": None}},
        overnight_context=overnight_context,
        predictions=predictions,
    )

    assert report["candidate_count"] == 2
    assert report["refine_pool_size"] == 1
    assert report["top20_quality"][0]["ts_code"] == "000001.SZ"
    assert (tmp_path / "data_quality_report.json").exists()
    assert (tmp_path / "data_quality_report.md").exists()


def test_quality_report_detects_empty_concept_cache(tmp_path, monkeypatch):
    cache_dir = tmp_path / "concept_detail"
    cache_dir.mkdir()
    cache_path = cache_dir / "000001.SZ.json"
    cache_path.write_text(
        json.dumps({"meta": {"empty": True, "empty_reason": "no_rows"}, "rows": []}, ensure_ascii=False),
        encoding="utf-8",
    )

    monkeypatch.setattr(
        "hot_stock_agent.reports.quality_report.concept_detail_path",
        lambda code: cache_dir / f"{code}.json",
    )

    report = build_quality_report(
        trade_date="20260515",
        stage_timings={"total": 1.0},
        candidate_result={"candidates": ["000001.SZ"]},
        collector_results={},
        overnight_context={"refine_pool": {"refine_pool_size": 1, "reasons_by_code": {"000001.SZ": []}}},
        predictions=[],
    )

    assert report["concept_detail"]["empty_concept_codes"] == ["000001.SZ"]


def test_quality_report_accepts_legacy_list_wrapped_concept_cache(tmp_path, monkeypatch):
    cache_dir = tmp_path / "concept_detail"
    cache_dir.mkdir()
    cache_path = cache_dir / "000001.SZ.json"
    cache_path.write_text(
        json.dumps([{"meta": {"empty": True, "empty_reason": "no_rows"}, "rows": []}], ensure_ascii=False),
        encoding="utf-8",
    )

    monkeypatch.setattr(
        "hot_stock_agent.reports.quality_report.concept_detail_path",
        lambda code: cache_dir / f"{code}.json",
    )

    report = build_quality_report(
        trade_date="20260515",
        stage_timings={"total": 1.0},
        candidate_result={"candidates": ["000001.SZ"]},
        collector_results={},
        overnight_context={"refine_pool": {"refine_pool_size": 1, "reasons_by_code": {"000001.SZ": []}}},
        predictions=[],
    )

    assert report["concept_detail"]["empty_concept_codes"] == ["000001.SZ"]


def test_quality_report_includes_collector_timings_and_optimization_hints():
    report = build_quality_report(
        trade_date="20260515",
        stage_timings={"total": 20.0},
        candidate_result={"candidates": ["000001.SZ"]},
        collector_results={
            "popularity": {"ths_hot": [{"ts_code": "000001.SZ"}], "dc_hot": None},
            "capital_flow": {"moneyflow_dc": []},
            "_meta": {
                "collectors": {
                    "popularity": {
                        "elapsed_seconds": 14.4,
                        "status": "success",
                        "datasets": {
                            "ths_hot": {"status": "available", "rows": 1},
                            "dc_hot": {"status": "missing", "rows": 0},
                        },
                    },
                    "capital_flow": {
                        "elapsed_seconds": 11.3,
                        "status": "success",
                        "datasets": {
                            "moneyflow_dc": {"status": "missing", "rows": 0},
                        },
                    },
                }
            },
        },
        overnight_context={"refine_pool": {"refine_pool_size": 0, "reasons_by_code": {}}},
        predictions=[],
    )

    assert report["collector_timings"][0]["name"] == "popularity"
    assert report["collector_timings"][0]["missing_datasets"] == ["dc_hot"]
    assert report["optimization_hints"][0]["collector"] == "popularity"


def test_quality_report_markdown_renders_collector_sections(tmp_path):
    report = write_quality_report(
        tmp_path,
        trade_date="20260515",
        stage_timings={"total": 20.0},
        candidate_result={"candidates": ["000001.SZ"]},
        collector_results={
            "_meta": {
                "collectors": {
                    "popularity": {
                        "elapsed_seconds": 14.4,
                        "status": "success",
                        "datasets": {"dc_hot": {"status": "missing", "rows": 0}},
                    }
                }
            }
        },
        overnight_context={"refine_pool": {"refine_pool_size": 0, "reasons_by_code": {}}},
        predictions=[],
    )

    md = (tmp_path / "data_quality_report.md").read_text(encoding="utf-8")
    assert report["optimization_hints"]
    assert "## Collector 耗时" in md
    assert "## 优化建议" in md
    assert "popularity" in md
