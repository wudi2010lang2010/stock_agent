from hot_stock_agent.storage.duckdb_store import DuckDBStore
from hot_stock_agent.storage.sqlite_store import SQLiteStore
from hot_stock_agent.services.strategy_metrics_service import StrategyMetricsService


def _make_service(tmp_path) -> StrategyMetricsService:
    sqlite_store = SQLiteStore(str(tmp_path / "web_system.db"))
    duck_store = DuckDBStore(str(tmp_path / "quotes.duckdb"))
    return StrategyMetricsService(sqlite_store, duck_store)


def _seed_closed_positions(sqlite_store):
    with sqlite_store.get_conn() as conn:
        for idx, pnl, ret, bucket in [
            (1, 500.0, 5.0, "core_1_3"),
            (2, -300.0, -3.0, "core_1_3"),
            (3, 200.0, 2.0, "backup_4_10"),
        ]:
            conn.execute("""
                INSERT INTO positions (
                    position_id, code, name, quantity, available_quantity,
                    cost_price, current_price, status, opened_at, closed_at,
                    realized_pnl, realized_return_pct, holding_days,
                    closed_reason, candidate_bucket
                ) VALUES (?, ?, ?, 0, 0, 10.0, 10.0, 'closed',
                          '2026-05-20 09:35:00', '2026-05-22 10:30:00',
                          ?, ?, 2, ?, ?)
            """, (
                f"pos_rt_{idx}", f"6000{idx}.SH", f"实盘股{idx}",
                pnl, ret, "止盈" if pnl > 0 else "止损", bucket,
            ))


def test_metrics_dashboard_includes_real_trade_summary(tmp_path):
    service = _make_service(tmp_path)
    _seed_closed_positions(service.sqlite_store)

    dashboard = service.get_metrics_dashboard(window_name="all", horizon_days=5)

    rts = dashboard["real_trade_summary"]
    assert rts["closed_count"] == 3
    assert rts["win_count"] == 2
    assert rts["loss_count"] == 1
    assert rts["win_rate"] == round(2 / 3, 4)
    assert rts["cumulative_pnl"] == 400.0  # 500 - 300 + 200


def test_metrics_dashboard_includes_real_trade_groups(tmp_path):
    service = _make_service(tmp_path)
    _seed_closed_positions(service.sqlite_store)

    dashboard = service.get_metrics_dashboard(window_name="all", horizon_days=5)

    groups = dashboard["real_trade_groups"]
    assert len(groups) == 2
    group_map = {g["group_key"]: g for g in groups}
    assert group_map["core_1_3"]["closed_count"] == 2
    assert group_map["core_1_3"]["win_count"] == 1
    assert group_map["backup_4_10"]["closed_count"] == 1
    assert group_map["backup_4_10"]["win_count"] == 1
