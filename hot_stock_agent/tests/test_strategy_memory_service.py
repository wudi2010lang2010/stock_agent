from hot_stock_agent.storage.sqlite_store import SQLiteStore
from hot_stock_agent.storage.duckdb_store import DuckDBStore
from hot_stock_agent.services.strategy_memory_service import StrategyMemoryService


def _seed_snapshot(duck_store, snapshot_id="snap_p4_1", run_id="run_p4", trade_date="20260520"):
    with duck_store.get_conn(write_mode=True) as conn:
        conn.execute("""
            INSERT OR REPLACE INTO strategy_snapshots (
                snapshot_id, run_id, trade_date, rank, candidate_bucket,
                code, name, layer, total_score, first_score,
                score_details_json, theme, sector, buy_trigger_condition,
                trading_strategy_json, reference_price, reference_price_source,
                reference_price_time
            ) VALUES (?, ?, ?, 1, 'core_1_3', '600001.SH', 'P4测试股', 'A',
                      88.0, 70.0, '{}', '机器人', '机器人',
                      '放量突破', '{"take_profit":"分批止盈"}',
                      10.0, 'close_price', ?)
        """, (snapshot_id, run_id, trade_date, trade_date))


def test_sync_memory_items_from_strategy_snapshots(tmp_path):
    sqlite_store = SQLiteStore(str(tmp_path / "web_system.db"))
    duck_store = DuckDBStore(str(tmp_path / "quotes.duckdb"))
    _seed_snapshot(duck_store)

    service = StrategyMemoryService(sqlite_store, duck_store)
    result = service.sync_memory_items(trade_date="20260520")

    assert result["items_created"] == 1
    assert result["items_updated"] == 0

    with sqlite_store.get_conn() as conn:
        row = conn.execute(
            "SELECT * FROM strategy_memory_items WHERE snapshot_id = 'snap_p4_1'"
        ).fetchone()

    assert row is not None
    assert row["trade_date"] == "20260520"
    assert row["workflow_type"] == "premarket"
    assert row["candidate_bucket"] == "core_1_3"
    assert row["reference_price"] == 10.0


def test_sync_memory_items_is_idempotent(tmp_path):
    sqlite_store = SQLiteStore(str(tmp_path / "web_system.db"))
    duck_store = DuckDBStore(str(tmp_path / "quotes.duckdb"))
    _seed_snapshot(duck_store)

    service = StrategyMemoryService(sqlite_store, duck_store)
    first = service.sync_memory_items(trade_date="20260520")
    second = service.sync_memory_items(trade_date="20260520")

    assert first["items_created"] == 1
    assert second["items_created"] == 0
    assert second["items_updated"] == 1

    with sqlite_store.get_conn() as conn:
        count = conn.execute(
            "SELECT COUNT(*) AS cnt FROM strategy_memory_items WHERE snapshot_id = 'snap_p4_1'"
        ).fetchone()["cnt"]
    assert count == 1


def test_refresh_trade_links_marks_plan_position_and_closed_trade(tmp_path):
    sqlite_store = SQLiteStore(str(tmp_path / "web_system.db"))
    duck_store = DuckDBStore(str(tmp_path / "quotes.duckdb"))
    _seed_snapshot(duck_store)
    service = StrategyMemoryService(sqlite_store, duck_store)
    service.sync_memory_items(trade_date="20260520")

    with sqlite_store.get_conn() as conn:
        conn.execute("""
            INSERT INTO buy_plans (
                plan_id, run_id, code, name, price, quantity, status, source,
                source_snapshot_id, planned_at
            ) VALUES ('plan_p4_1', 'run_p4', '600001.SH', 'P4测试股', 10.0, 1000,
                      'confirmed', 'core_selection', 'snap_p4_1', '2026-05-20 09:20:00')
        """)
        conn.execute("""
            INSERT INTO positions (
                position_id, code, name, quantity, available_quantity, cost_price,
                current_price, status, opened_at, closed_at, realized_pnl,
                source_snapshot_id
            ) VALUES ('pos_p4_1', '600001.SH', 'P4测试股', 0, 0, 10.0, 11.0,
                      'closed', '2026-05-20 09:31:00', '2026-05-23 10:00:00',
                      1000.0, 'snap_p4_1')
        """)

    result = service.refresh_trade_links(trade_date="20260520")

    assert result["items_updated"] == 1
    with sqlite_store.get_conn() as conn:
        row = conn.execute(
            "SELECT has_buy_plan, has_confirmed_buy, has_closed_trade, source_plan_id, source_position_id "
            "FROM strategy_memory_items WHERE snapshot_id = 'snap_p4_1'"
        ).fetchone()

    assert row["has_buy_plan"] == 1
    assert row["has_confirmed_buy"] == 1
    assert row["has_closed_trade"] == 1
    assert row["source_plan_id"] == "plan_p4_1"
    assert row["source_position_id"] == "pos_p4_1"
