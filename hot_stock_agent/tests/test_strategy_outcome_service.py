from hot_stock_agent.storage.sqlite_store import SQLiteStore
from hot_stock_agent.storage.duckdb_store import DuckDBStore
from hot_stock_agent.services.strategy_outcome_service import StrategyOutcomeService


def _seed_memory(sqlite_store):
    with sqlite_store.get_conn() as conn:
        conn.execute("""
            INSERT INTO strategy_memory_items (
                memory_id, snapshot_id, run_id, trade_date, workflow_type,
                code, name, rank, candidate_bucket, layer, reference_price
            ) VALUES (
                'mem_snap_p4_1', 'snap_p4_1', 'run_p4', '20260520', 'premarket',
                '600001.SH', 'P4测试股', 1, 'core_1_3', 'A', 10.0
            )
        """)


def _seed_quotes(duck_store, code="600001.SH"):
    rows = [
        ("20260520", 10.0, 10.2, 9.8, 10.0),
        ("20260521", 10.5, 10.8, 10.1, 10.6),
        ("20260522", 10.7, 11.0, 10.4, 10.9),
        ("20260525", 10.9, 11.5, 10.8, 11.2),
        ("20260526", 11.1, 11.4, 10.7, 10.8),
        ("20260527", 10.8, 10.9, 9.4, 9.8),
    ]
    with duck_store.get_conn(write_mode=True) as conn:
        for trade_date, open_p, high, low, close in rows:
            conn.execute("""
                INSERT OR REPLACE INTO daily_quotes (
                    code, trade_date, open, high, low, close,
                    open_qfq, high_qfq, low_qfq, close_qfq
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (code, trade_date, open_p, high, low, close, open_p, high, low, close))


def test_compute_success_outcome_for_horizon(tmp_path):
    sqlite_store = SQLiteStore(str(tmp_path / "web_system.db"))
    duck_store = DuckDBStore(str(tmp_path / "quotes.duckdb"))
    _seed_memory(sqlite_store)
    _seed_quotes(duck_store)

    service = StrategyOutcomeService(sqlite_store, duck_store)
    result = service.compute_outcome("mem_snap_p4_1", horizon_days=3)

    assert result["data_status"] == "success"
    assert result["end_date"] == "20260525"
    assert result["close_return_pct"] == 12.0
    assert result["max_return_pct"] == 15.0
    assert result["max_drawdown_pct"] == 0
    assert result["hit_profit_3"] == 1
    assert result["hit_profit_5"] == 1
    assert result["hit_stop_3"] == 0


def test_compute_pending_when_not_enough_future_trading_days(tmp_path):
    sqlite_store = SQLiteStore(str(tmp_path / "web_system.db"))
    duck_store = DuckDBStore(str(tmp_path / "quotes.duckdb"))
    _seed_memory(sqlite_store)
    _seed_quotes(duck_store)

    service = StrategyOutcomeService(sqlite_store, duck_store)
    result = service.compute_outcome("mem_snap_p4_1", horizon_days=20)

    assert result["data_status"] == "pending"
    assert result["error_message"] == "未来交易日不足"


def test_compute_missing_data_when_no_quotes(tmp_path):
    sqlite_store = SQLiteStore(str(tmp_path / "web_system.db"))
    duck_store = DuckDBStore(str(tmp_path / "quotes.duckdb"))
    _seed_memory(sqlite_store)
    # Initialize DuckDB file (empty — no quotes rows) so read mode succeeds
    with duck_store.get_conn(write_mode=True):
        pass

    service = StrategyOutcomeService(sqlite_store, duck_store)
    result = service.compute_outcome("mem_snap_p4_1", horizon_days=1)

    assert result["data_status"] == "missing_data"
