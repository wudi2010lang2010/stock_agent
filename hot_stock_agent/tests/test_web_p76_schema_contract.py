from pathlib import Path

from hot_stock_agent.storage.db_initializer import DBInitializer


def test_strategy_snapshots_has_p76_columns(tmp_path: Path):
    sqlite_path = tmp_path / "web_system.db"
    duckdb_path = tmp_path / "quotes.duckdb"
    DBInitializer(sqlite_path=str(sqlite_path), duckdb_path=str(duckdb_path)).initialize()

    import duckdb
    conn = duckdb.connect(str(duckdb_path))
    try:
        # 表可能为空，检查列
        cols = {row[0] for row in conn.execute("DESCRIBE strategy_snapshots").fetchall()}
        assert "dragon_type" in cols
        assert "dragon_confidence" in cols
        assert "dragon_reason" in cols
        assert "dragon_verify" in cols
        assert "trade_plan_json" in cols
    finally:
        conn.close()
