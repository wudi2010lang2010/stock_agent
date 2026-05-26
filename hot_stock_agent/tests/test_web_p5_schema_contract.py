from hot_stock_agent.storage.sqlite_store import SQLiteStore


def _columns(conn, table: str) -> set[str]:
    return {row[1] for row in conn.execute(f"PRAGMA table_info({table})").fetchall()}


def test_trades_has_manual_sell_review_columns(tmp_path):
    store = SQLiteStore(str(tmp_path / "web_system.db"))
    with store.get_conn() as conn:
        cols = _columns(conn, "trades")

    required = {
        "realized_pnl",
        "return_pct",
        "reason",
        "discipline_tag",
        "source_alert_id",
        "is_t1_compliant",
        "holding_days",
        "updated_at",
    }
    assert required <= cols


def test_positions_has_closed_review_columns(tmp_path):
    store = SQLiteStore(str(tmp_path / "web_system.db"))
    with store.get_conn() as conn:
        cols = _columns(conn, "positions")

    required = {
        "closed_reason",
        "closed_trade_id",
        "realized_return_pct",
        "holding_days",
        "discipline_summary",
        "last_sell_price",
    }
    assert required <= cols
