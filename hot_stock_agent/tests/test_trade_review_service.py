from hot_stock_agent.storage.sqlite_store import SQLiteStore
from hot_stock_agent.services.trade_review_service import TradeReviewService


def _seed_closed_positions(sqlite_store):
    with sqlite_store.get_conn() as conn:
        for idx, pnl, ret in [(1, 500.0, 5.0), (2, -300.0, -3.0)]:
            conn.execute("""
                INSERT INTO positions (
                    position_id, code, name, quantity, available_quantity,
                    cost_price, current_price, status, opened_at, closed_at,
                    realized_pnl, realized_return_pct, holding_days,
                    closed_reason, candidate_bucket
                ) VALUES (?, ?, ?, 0, 0, 10.0, 10.0, 'closed',
                          '2026-05-20 09:35:00', '2026-05-22 10:30:00',
                          ?, ?, 2, ?, 'core_1_3')
            """, (
                f"pos_closed_{idx}", f"60000{idx}.SH", f"复盘股{idx}",
                pnl, ret, "止盈" if pnl > 0 else "止损",
            ))


def test_trade_review_summary_counts_closed_positions_only(tmp_path):
    store = SQLiteStore(str(tmp_path / "web_system.db"))
    _seed_closed_positions(store)
    service = TradeReviewService(store)

    result = service.get_review_dashboard(window="all")

    assert result["summary"]["closed_count"] == 2
    assert result["summary"]["win_count"] == 1
    assert result["summary"]["loss_count"] == 1
    assert result["summary"]["win_rate"] == 0.5
    assert result["summary"]["cumulative_realized_pnl"] == 200.0
    assert len(result["closed_positions"]) == 2
