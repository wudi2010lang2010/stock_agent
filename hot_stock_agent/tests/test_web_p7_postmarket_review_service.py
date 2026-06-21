import json
from pathlib import Path

from hot_stock_agent.storage.db_initializer import DBInitializer
from hot_stock_agent.storage.sqlite_store import SQLiteStore
from hot_stock_agent.storage.duckdb_store import DuckDBStore
from hot_stock_agent.services.postmarket_review_service import PostmarketReviewService


def _stores(tmp_path: Path):
    sqlite_path = tmp_path / "web_system.db"
    duckdb_path = tmp_path / "quotes.duckdb"
    DBInitializer(sqlite_path=str(sqlite_path), duckdb_path=str(duckdb_path)).initialize()
    return SQLiteStore(str(sqlite_path)), DuckDBStore(str(duckdb_path))


def _seed_day(sqlite_store: SQLiteStore):
    with sqlite_store.get_conn() as conn:
        conn.execute(
            """
            INSERT INTO workflow_runs(run_id, workflow_type, trade_date, status, finished_at)
            VALUES('run_p7', 'premarket', '20260526', 'success', '2026-05-26 09:20:00')
            """
        )
        conn.execute(
            """
            INSERT INTO buy_plans(
                plan_id, run_id, code, name, price, quantity, status, source,
                planned_at, source_snapshot_id
            )
            VALUES(
                'plan_pending', 'run_p7', '000001.SZ', '平安银行', 10.0, 100,
                'planned', 'core_candidate', '2026-05-26 09:31:00', 'snap_1'
            )
            """
        )
        conn.execute(
            """
            INSERT INTO positions(
                position_id, code, name, quantity, available_quantity,
                cost_price, current_price, status, opened_at
            )
            VALUES(
                'pos_1', '000002.SZ', '万科A', 100, 100,
                10.0, 9.4, 'open', '2026-05-26 09:40:00'
            )
            """
        )
        conn.execute(
            """
            INSERT INTO alerts(
                alert_id, position_id, code, name, alert_type, severity,
                trigger_price, trigger_time, message, is_read
            )
            VALUES(
                'alert_1', 'pos_1', '000002.SZ', '万科A', 'stop_loss',
                'high', 9.4, '2026-05-26 10:30:00', '触发止损提醒', 0
            )
            """
        )
        conn.execute(
            """
            INSERT INTO trades(
                trade_id, position_id, code, name, side, price, quantity,
                trade_time, amount, realized_pnl, return_pct, reason,
                discipline_tag, is_t1_compliant, holding_days
            )
            VALUES(
                'sell_1', 'pos_1', '000002.SZ', '万科A', 'sell', 9.4, 50,
                '2026-05-26 14:30:00', 470.0, -30.0, -6.0, '',
                '', 0, 0
            )
            """
        )


def test_get_review_missing(tmp_path):
    sqlite_store, duck_store = _stores(tmp_path)
    service = PostmarketReviewService(sqlite_store, duck_store)

    result = service.get_review("20260526")

    assert result["status"] == "missing"
    assert result["review"] is None


def test_generate_review_persists_discipline_and_focus(tmp_path):
    sqlite_store, duck_store = _stores(tmp_path)
    _seed_day(sqlite_store)
    service = PostmarketReviewService(sqlite_store, duck_store)

    result = service.generate_review("20260526", force=True)

    assert result["status"] in ("success", "partial")
    assert result["created"] is True
    review = result["review"]
    assert review["trade_date"] == "20260526"
    assert review["summary"]["planned_count"] == 1
    assert review["summary"]["sell_trade_count"] == 1
    assert review["summary"]["t1_violation_count"] == 1
    discipline_types = {item["type"] for item in review["discipline"]}
    assert "pending_buy_plan" in discipline_types
    assert "unread_alert" in discipline_types
    assert "t1_violation" in discipline_types
    focus_types = {item["focus_type"] for item in review["next_day_focus"]}
    assert "position_watch" in focus_types
    assert "risk_follow_up" in focus_types
    assert "20260526 盘后复盘" in review["review_markdown"]

    with sqlite_store.get_conn() as conn:
        row = conn.execute(
            "SELECT * FROM postmarket_reviews WHERE trade_date = ?",
            ("20260526",),
        ).fetchone()
    assert row is not None
    assert json.loads(row["summary_json"])["t1_violation_count"] == 1


def test_generate_review_without_force_returns_existing(tmp_path):
    sqlite_store, duck_store = _stores(tmp_path)
    _seed_day(sqlite_store)
    service = PostmarketReviewService(sqlite_store, duck_store)

    first = service.generate_review("20260526", force=True)
    second = service.generate_review("20260526", force=False)

    assert second["created"] is False
    assert second["review"]["review_id"] == first["review"]["review_id"]
