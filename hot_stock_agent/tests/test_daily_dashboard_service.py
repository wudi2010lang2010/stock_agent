from hot_stock_agent.storage.sqlite_store import SQLiteStore
from hot_stock_agent.storage.duckdb_store import DuckDBStore
from hot_stock_agent.services.daily_dashboard_service import DailyDashboardService


def test_daily_dashboard_empty_shape(tmp_path):
    sqlite_store = SQLiteStore(str(tmp_path / "web_system.db"))
    duckdb_store = DuckDBStore(str(tmp_path / "quotes.duckdb"))
    service = DailyDashboardService(sqlite_store, duckdb_store)

    result = service.get_dashboard(trade_date="20260526")

    assert result["trade_date"] == "20260526"
    assert result["data_status"] in ("success", "partial")
    for key in [
        "status_bar",
        "premarket",
        "plans",
        "positions",
        "sells",
        "strategy_memory",
        "discipline",
        "next_actions",
    ]:
        assert key in result

    assert result["premarket"]["data_status"] in ("missing", "empty", "error")
    assert result["plans"]["data_status"] == "empty"
    assert result["positions"]["data_status"] == "empty"
    assert result["sells"]["data_status"] == "empty"


def _seed_daily_dashboard_data(sqlite_store):
    with sqlite_store.get_conn() as conn:
        conn.execute("""
            INSERT INTO workflow_runs (
                run_id, workflow_type, trade_date, status, started_at, finished_at, summary
            ) VALUES (
                'run_p6', 'premarket', '20260526', 'success',
                '2026-05-26 08:50:00', '2026-05-26 09:05:00', '{}'
            )
        """)
        conn.execute("""
            INSERT INTO buy_plans (
                plan_id, run_id, code, name, price, reference_price, planned_price,
                quantity, status, source, source_snapshot_id, planned_at, notes
            ) VALUES (
                'plan_p6', 'run_p6', '000001.SZ', '平安银行', 10.0, 10.0, 10.0,
                100, 'confirmed', 'core_candidate', 'snap_p6_1',
                '2026-05-26 09:10:00', 'P6测试计划'
            )
        """)
        conn.execute("""
            INSERT INTO positions (
                position_id, code, name, quantity, available_quantity, cost_price,
                current_price, status, opened_at, source_snapshot_id, candidate_bucket
            ) VALUES (
                'pos_p6_open', '000001.SZ', '平安银行', 100, 100, 10.0,
                10.5, 'open', '2026-05-26 09:35:00', 'snap_p6_1', 'core_1_3'
            )
        """)
        conn.execute("""
            INSERT INTO exit_strategies (
                strategy_id, position_id, stop_loss_pct, target_profit_pct, trailing_trigger_pct,
                trailing_drawdown_pct, created_at, updated_at
            ) VALUES (
                'strat_p6_1', 'pos_p6_open', -5.0, 10.0, 5.0, 1.5,
                '2026-05-26 09:35:00', '2026-05-26 09:35:00'
            )
        """)
        conn.execute("""
            INSERT INTO alerts (
                alert_id, position_id, code, name, alert_type, trigger_price,
                trigger_time, message, is_read, severity, data_status
            ) VALUES (
                'alt_p6_1', 'pos_p6_open', '000001.SZ', '平安银行',
                'take_profit', 10.5, '2026-05-26 10:00:00',
                '接近止盈', 0, 'info', 'normal'
            )
        """)
        conn.execute("""
            INSERT INTO positions (
                position_id, code, name, quantity, available_quantity, cost_price,
                current_price, status, opened_at, closed_at, realized_pnl,
                realized_return_pct, holding_days, closed_trade_id, candidate_bucket
            ) VALUES (
                'pos_p6_closed', '000002.SZ', '万科A', 0, 0, 10.0,
                10.0, 'closed', '2026-05-26 09:35:00',
                '2026-05-26 14:30:00', 50.0, 5.0, 0,
                'tr_sell_p6', 'core_1_3'
            )
        """)
        conn.execute("""
            INSERT INTO trades (
                trade_id, position_id, code, name, side, price, quantity,
                trade_time, amount, realized_pnl, return_pct, discipline_tag,
                is_t1_compliant, holding_days
            ) VALUES (
                'tr_sell_p6', 'pos_p6_closed', '000002.SZ', '万科A',
                'sell', 10.5, 100, '2026-05-26 14:30:00',
                1050.0, 50.0, 5.0, 'take_profit', 0, 0
            )
        """)
        # 部分卖出：open 持仓今日卖出 50 股
        conn.execute("""
            INSERT INTO trades (
                trade_id, position_id, code, name, side, price, quantity,
                trade_time, amount, realized_pnl, return_pct, discipline_tag,
                is_t1_compliant, holding_days
            ) VALUES (
                'tr_sell_p6_partial', 'pos_p6_open', '000001.SZ', '平安银行',
                'sell', 10.8, 50, '2026-05-26 11:00:00',
                540.0, 40.0, 8.0, 'manual_reduce', 0, 0
            )
        """)


def test_daily_dashboard_aggregates_existing_p1_p5_data(tmp_path):
    sqlite_store = SQLiteStore(str(tmp_path / "web_system.db"))
    duckdb_store = DuckDBStore(str(tmp_path / "quotes.duckdb"))
    _seed_daily_dashboard_data(sqlite_store)

    service = DailyDashboardService(sqlite_store, duckdb_store)
    result = service.get_dashboard(trade_date="20260526")

    assert result["status_bar"]["premarket_status"] == "success"
    assert result["plans"]["confirmed_count"] == 1
    assert result["positions"]["open_count"] == 1
    assert result["positions"]["unread_alert_count"] == 1
    assert result["sells"]["closed_today_count"] == 1
    # realized_pnl 来自今日所有 sell trades: 50.0 + 40.0 = 90.0
    assert result["sells"]["realized_pnl_today"] == 90.0
    # t1_violation_count: 两笔同日卖出均为 is_t1_compliant=0
    assert result["sells"]["t1_violation_count"] == 2
    # items 应包含今日所有 sell trades（含部分卖出）
    assert len(result["sells"]["items"]) == 2
    trade_ids = [t["trade_id"] for t in result["sells"]["items"]]
    assert "tr_sell_p6" in trade_ids
    assert "tr_sell_p6_partial" in trade_ids
    # 部分卖出的 open 持仓仍保持 open 状态
    partial_items = [t for t in result["sells"]["items"] if t["trade_id"] == "tr_sell_p6_partial"]
    assert len(partial_items) == 1
    assert partial_items[0]["position_status"] == "open"
    assert any(item["type"] == "t1_violation" for item in result["discipline"]["items"])
    assert any(action["action_type"] == "review_alerts" for action in result["next_actions"])
