from hot_stock_agent.storage.sqlite_store import SQLiteStore
from hot_stock_agent.storage.duckdb_store import DuckDBStore
from hot_stock_agent.services.strategy_metrics_service import StrategyMetricsService


def _seed_success_rows(sqlite_store):
    with sqlite_store.get_conn() as conn:
        for idx, bucket in enumerate(["core_1_3", "backup_4_10"], start=1):
            memory_id = f"mem_metric_{idx}"
            conn.execute("""
                INSERT INTO strategy_memory_items (
                    memory_id, snapshot_id, trade_date, workflow_type, code, name,
                    rank, candidate_bucket, layer, theme, reference_price,
                    has_buy_plan, has_confirmed_buy
                ) VALUES (?, ?, '20260520', 'premarket', ?, ?, ?, ?, 'A',
                          '机器人', 10.0, ?, ?)
            """, (
                memory_id, f"snap_metric_{idx}", f"60000{idx}.SH", f"样本{idx}",
                idx, bucket, 1 if idx == 1 else 0, 1 if idx == 1 else 0,
            ))
            conn.execute("""
                INSERT INTO strategy_memory_outcomes (
                    outcome_id, memory_id, horizon_days, start_date, end_date,
                    reference_price, end_close_price, max_high_price, min_low_price,
                    close_return_pct, max_return_pct, max_drawdown_pct,
                    hit_profit_3, hit_profit_5, hit_stop_3, hit_stop_5, data_status
                ) VALUES (?, ?, 5, '20260520', '20260527', 10.0, ?, ?, ?,
                          ?, ?, ?, ?, ?, 0, 0, 'success')
            """, (
                f"out_{memory_id}_5d", memory_id,
                10.6 if idx == 1 else 9.8,
                10.8 if idx == 1 else 10.2,
                9.9 if idx == 1 else 9.7,
                6.0 if idx == 1 else -2.0,
                8.0 if idx == 1 else 2.0,
                1.0 if idx == 1 else 3.0,
                1 if idx == 1 else 0,
                1 if idx == 1 else 0,
            ))


def test_rebuild_metrics_writes_summary_and_bucket_groups(tmp_path):
    sqlite_store = SQLiteStore(str(tmp_path / "web_system.db"))
    duck_store = DuckDBStore(str(tmp_path / "quotes.duckdb"))
    _seed_success_rows(sqlite_store)

    service = StrategyMetricsService(sqlite_store, duck_store)
    result = service.rebuild_metrics(metric_date="20260528")

    assert result["metrics_written"] > 0
    with sqlite_store.get_conn() as conn:
        all_metric = conn.execute("""
            SELECT * FROM strategy_memory_metrics
            WHERE window_name = 'all' AND group_type = 'all'
              AND group_value = 'all' AND horizon_days = 5
        """).fetchone()
        core_metric = conn.execute("""
            SELECT * FROM strategy_memory_metrics
            WHERE window_name = 'all' AND group_type = 'candidate_bucket'
              AND group_value = 'core_1_3' AND horizon_days = 5
        """).fetchone()

    assert all_metric is not None
    assert all_metric["sample_count"] == 2
    assert all_metric["success_count"] == 2
    assert all_metric["win_rate_profit_5"] == 0.5
    assert core_metric is not None
    assert core_metric["sample_count"] == 1
    assert core_metric["win_rate_profit_5"] == 1.0


def test_dashboard_returns_summary_and_groups(tmp_path):
    sqlite_store = SQLiteStore(str(tmp_path / "web_system.db"))
    duck_store = DuckDBStore(str(tmp_path / "quotes.duckdb"))
    _seed_success_rows(sqlite_store)

    service = StrategyMetricsService(sqlite_store, duck_store)
    service.rebuild_metrics(metric_date="20260528")
    dashboard = service.get_metrics_dashboard(window_name="all", horizon_days=5)

    assert dashboard["window"] == "all"
    assert dashboard["horizon_days"] == 5
    assert dashboard["summary"]["sample_count"] == 2
    assert any(g["group_type"] == "candidate_bucket" for g in dashboard["groups"])
