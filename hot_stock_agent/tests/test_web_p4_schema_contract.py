from hot_stock_agent.storage.sqlite_store import SQLiteStore


def _columns(conn, table_name: str) -> set[str]:
    rows = conn.execute(f"PRAGMA table_info({table_name})").fetchall()
    return {row["name"] for row in rows}


def test_strategy_memory_tables_are_created(tmp_path):
    store = SQLiteStore(str(tmp_path / "web_system.db"))

    with store.get_conn() as conn:
        tables = {
            row["name"]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        }

    assert "strategy_memory_items" in tables
    assert "strategy_memory_outcomes" in tables
    assert "strategy_memory_metrics" in tables


def test_strategy_memory_items_columns(tmp_path):
    store = SQLiteStore(str(tmp_path / "web_system.db"))
    with store.get_conn() as conn:
        cols = _columns(conn, "strategy_memory_items")

    required = {
        "memory_id", "snapshot_id", "run_id", "trade_date", "workflow_type",
        "code", "name", "rank", "candidate_bucket", "layer",
        "total_score", "first_score", "theme", "buy_trigger_condition",
        "trading_strategy_json", "reference_price", "reference_price_source",
        "reference_price_time", "has_buy_plan", "has_confirmed_buy",
        "has_closed_trade", "source_plan_id", "source_position_id",
        "created_at", "updated_at",
    }
    assert required <= cols


def test_strategy_memory_outcomes_columns(tmp_path):
    store = SQLiteStore(str(tmp_path / "web_system.db"))
    with store.get_conn() as conn:
        cols = _columns(conn, "strategy_memory_outcomes")

    required = {
        "outcome_id", "memory_id", "horizon_days", "start_date", "end_date",
        "reference_price", "end_close_price", "max_high_price", "min_low_price",
        "close_return_pct", "max_return_pct", "max_drawdown_pct",
        "hit_profit_3", "hit_profit_5", "hit_stop_3", "hit_stop_5",
        "data_status", "error_message", "computed_at", "created_at", "updated_at",
    }
    assert required <= cols


def test_strategy_memory_metrics_columns(tmp_path):
    store = SQLiteStore(str(tmp_path / "web_system.db"))
    with store.get_conn() as conn:
        cols = _columns(conn, "strategy_memory_metrics")

    required = {
        "metric_id", "metric_date", "window_name", "window_start", "window_end",
        "group_type", "group_value", "horizon_days", "sample_count",
        "success_count", "avg_close_return_pct", "avg_max_return_pct",
        "avg_max_drawdown_pct", "win_rate_profit_3", "win_rate_profit_5",
        "stop_rate_3", "stop_rate_5", "computed_at",
    }
    assert required <= cols
