import pytest

from hot_stock_agent.storage.sqlite_store import SQLiteStore
from hot_stock_agent.storage.duckdb_store import DuckDBStore
from hot_stock_agent.services.trade_close_service import TradeCloseService, TradeCloseError


def _seed_open_position(sqlite_store, quantity=1000, available_quantity=1000):
    with sqlite_store.get_conn() as conn:
        conn.execute("""
            INSERT INTO buy_plans (
                plan_id, code, name, price, quantity, status, source,
                source_snapshot_id, planned_at
            ) VALUES (
                'plan_p5_1', '600001.SH', 'P5测试股', 10.0, 1000,
                'confirmed', 'core', 'snap_p5_1', '2026-05-20 09:20:00'
            )
        """)
        conn.execute("""
            INSERT INTO positions (
                position_id, code, name, quantity, available_quantity,
                cost_price, current_price, status, opened_at,
                source_snapshot_id, candidate_bucket
            ) VALUES (
                'pos_p5_1', '600001.SH', 'P5测试股', ?, ?, 10.0, 10.5,
                'open', '2026-05-20 09:35:00', 'snap_p5_1', 'core_1_3'
            )
        """, (quantity, available_quantity))


def test_close_full_position_records_sell_trade_and_closes_position(tmp_path):
    sqlite_store = SQLiteStore(str(tmp_path / "web_system.db"))
    duck_store = DuckDBStore(str(tmp_path / "quotes.duckdb"))
    _seed_open_position(sqlite_store)

    service = TradeCloseService(sqlite_store, duck_store)
    result = service.record_sell(
        position_id="pos_p5_1",
        price=11.0,
        quantity=1000,
        trade_time="2026-05-22 10:30:00",
        reason="达到止盈目标",
        discipline_tag="take_profit",
        source_alert_id=None,
        notes="按计划止盈",
    )

    assert result["position_status"] == "closed"
    assert result["remaining_quantity"] == 0
    assert result["realized_pnl"] == 1000.0
    assert result["realized_return_pct"] == 10.0

    with sqlite_store.get_conn() as conn:
        pos = conn.execute("SELECT * FROM positions WHERE position_id = 'pos_p5_1'").fetchone()
        trade = conn.execute("SELECT * FROM trades WHERE trade_id = ?", (result["trade_id"],)).fetchone()

    assert pos["status"] == "closed"
    assert pos["closed_trade_id"] == result["trade_id"]
    assert pos["closed_reason"] == "达到止盈目标"
    assert pos["last_sell_price"] == 11.0
    assert trade["side"] == "sell"
    assert trade["reason"] == "达到止盈目标"
    assert trade["discipline_tag"] == "take_profit"


def test_partial_sell_keeps_position_open(tmp_path):
    sqlite_store = SQLiteStore(str(tmp_path / "web_system.db"))
    duck_store = DuckDBStore(str(tmp_path / "quotes.duckdb"))
    _seed_open_position(sqlite_store)

    service = TradeCloseService(sqlite_store, duck_store)
    result = service.record_sell(
        position_id="pos_p5_1",
        price=10.5,
        quantity=400,
        trade_time="2026-05-22 10:30:00",
        reason="降低仓位",
        discipline_tag="manual_reduce",
    )

    assert result["position_status"] == "open"
    assert result["remaining_quantity"] == 600

    with sqlite_store.get_conn() as conn:
        pos = conn.execute("SELECT * FROM positions WHERE position_id = 'pos_p5_1'").fetchone()
    assert pos["status"] == "open"
    assert pos["quantity"] == 600
    assert pos["available_quantity"] == 600
    assert pos["realized_pnl"] == 200.0


def test_rejects_oversell(tmp_path):
    sqlite_store = SQLiteStore(str(tmp_path / "web_system.db"))
    duck_store = DuckDBStore(str(tmp_path / "quotes.duckdb"))
    _seed_open_position(sqlite_store, quantity=1000, available_quantity=300)

    service = TradeCloseService(sqlite_store, duck_store)
    with pytest.raises(TradeCloseError) as exc:
        service.record_sell(
            position_id="pos_p5_1",
            price=10.5,
            quantity=400,
            trade_time="2026-05-22 10:30:00",
            reason="超量测试",
            discipline_tag="manual_other",
        )

    assert exc.value.status_code == 400
    assert "超过可用数量" in exc.value.message


def test_rejects_closed_position(tmp_path):
    sqlite_store = SQLiteStore(str(tmp_path / "web_system.db"))
    duck_store = DuckDBStore(str(tmp_path / "quotes.duckdb"))
    _seed_open_position(sqlite_store)
    service = TradeCloseService(sqlite_store, duck_store)
    service.record_sell(
        position_id="pos_p5_1",
        price=11.0,
        quantity=1000,
        trade_time="2026-05-22 10:30:00",
        reason="先关闭",
        discipline_tag="take_profit",
    )

    with pytest.raises(TradeCloseError) as exc:
        service.record_sell(
            position_id="pos_p5_1",
            price=11.2,
            quantity=100,
            trade_time="2026-05-23 10:30:00",
            reason="重复卖出",
            discipline_tag="manual_other",
        )

    assert exc.value.status_code == 400
    assert "已关闭" in exc.value.message


def test_final_close_uses_cumulative_return_pct(tmp_path):
    """分批卖出后最终清仓，realized_return_pct 为累计收益率而非最后一笔收益率"""
    sqlite_store = SQLiteStore(str(tmp_path / "web_system.db"))
    duck_store = DuckDBStore(str(tmp_path / "quotes.duckdb"))
    _seed_open_position(sqlite_store, quantity=100, available_quantity=100)

    service = TradeCloseService(sqlite_store, duck_store)

    # 第一批：50股 @ 12.0 → PnL = +100, return_pct = +20%
    r1 = service.record_sell(
        position_id="pos_p5_1", price=12.0, quantity=50,
        trade_time="2026-05-22 10:30:00", reason="部分止盈", discipline_tag="take_profit",
    )
    assert r1["position_status"] == "open"
    assert r1["total_realized_pnl"] == 100.0

    # 第二批：50股 @ 8.0 → PnL = -100, 累计 = 0
    r2 = service.record_sell(
        position_id="pos_p5_1", price=8.0, quantity=50,
        trade_time="2026-05-22 14:30:00", reason="止损", discipline_tag="stop_loss",
    )
    assert r2["position_status"] == "closed"
    assert r2["total_realized_pnl"] == 0.0

    # cumulative return_pct 应为 0%（+100-100=0），而非最后一笔的 -20%
    with sqlite_store.get_conn() as conn:
        pos = conn.execute("SELECT * FROM positions WHERE position_id = 'pos_p5_1'").fetchone()
    assert pos["realized_return_pct"] == 0.0


def test_same_day_sell_not_t1_compliant(tmp_path):
    """同日卖出 is_t1_compliant 应为 0"""
    sqlite_store = SQLiteStore(str(tmp_path / "web_system.db"))
    duck_store = DuckDBStore(str(tmp_path / "quotes.duckdb"))
    _seed_open_position(sqlite_store, quantity=100, available_quantity=100)

    service = TradeCloseService(sqlite_store, duck_store)
    r = service.record_sell(
        position_id="pos_p5_1", price=10.5, quantity=100,
        trade_time="2026-05-20 15:00:00",  # 同 opened_at 一天
        reason="同日卖出", discipline_tag="manual_other",
    )

    with sqlite_store.get_conn() as conn:
        trade = conn.execute("SELECT * FROM trades WHERE trade_id = ?", (r["trade_id"],)).fetchone()
    assert trade["is_t1_compliant"] == 0
