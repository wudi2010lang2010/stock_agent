from pathlib import Path

from hot_stock_agent.trading.ledger import (
    load_ledger,
    record_buy,
    record_sell,
    summarize_closed_trades,
)


def test_record_buy_creates_open_trade(tmp_path: Path):
    ledger_path = tmp_path / "ledger.json"

    trade = record_buy(
        ledger_path,
        ts_code="601678.SH",
        name="滨化股份",
        price=5.81,
        quantity=1000,
        buy_time="2026-05-15 10:30:00",
        reason="Top3 低仓试错",
        strategy_tags=["Top3", "低仓"],
        source_reports={"premarket": "prediction.md", "intraday": "intraday_1030.md"},
    )

    assert trade["trade_id"] == "20260515103000-601678.SH-1"
    assert trade["ts_code"] == "601678.SH"
    assert trade["name"] == "滨化股份"
    assert trade["buy_price"] == 5.81
    assert trade["quantity"] == 1000
    assert trade["remaining_quantity"] == 1000
    assert trade["buy_time"] == "2026-05-15 10:30:00"
    assert trade["status"] == "open"
    assert trade["stop_loss_pct"] == -5.0
    assert trade["reason"] == "Top3 低仓试错"
    assert trade["strategy_tags"] == ["Top3", "低仓"]
    assert trade["source_reports"] == {"premarket": "prediction.md", "intraday": "intraday_1030.md"}

    ledger = load_ledger(ledger_path)
    assert ledger["version"] == 1
    assert ledger["trades"] == [trade]


def test_record_buy_increments_sequence_for_same_time_and_code(tmp_path: Path):
    ledger_path = tmp_path / "ledger.json"

    first = record_buy(
        ledger_path,
        ts_code="601678.SH",
        name="滨化股份",
        price=5.81,
        quantity=1000,
        buy_time="2026-05-15 10:30:00",
    )
    second = record_buy(
        ledger_path,
        ts_code="601678.SH",
        name="滨化股份",
        price=5.82,
        quantity=500,
        buy_time="2026-05-15 10:30:00",
    )

    assert first["trade_id"] == "20260515103000-601678.SH-1"
    assert second["trade_id"] == "20260515103000-601678.SH-2"
    assert len(load_ledger(ledger_path)["trades"]) == 2


def test_record_sell_partially_reduces_remaining_quantity(tmp_path: Path):
    ledger_path = tmp_path / "ledger.json"
    trade = record_buy(
        ledger_path,
        ts_code="601678.SH",
        name="滨化股份",
        price=5.81,
        quantity=1000,
        buy_time="2026-05-15 10:30:00",
    )

    updated = record_sell(
        ledger_path,
        trade_id=trade["trade_id"],
        price=6.05,
        quantity=400,
        sell_time="2026-05-18 09:45:00",
        reason="纪律止盈",
    )

    assert updated["status"] == "open"
    assert updated["remaining_quantity"] == 600
    assert updated["sells"] == [
        {
            "sell_time": "2026-05-18 09:45:00",
            "price": 6.05,
            "quantity": 400,
            "reason": "纪律止盈",
            "realized_pnl": 96.0,
            "return_pct": 4.13,
        }
    ]


def test_record_sell_closes_trade_and_summary_uses_closed_trades(tmp_path: Path):
    ledger_path = tmp_path / "ledger.json"
    winning = record_buy(
        ledger_path,
        ts_code="601678.SH",
        name="滨化股份",
        price=5.81,
        quantity=1000,
        buy_time="2026-05-15 10:30:00",
    )
    losing = record_buy(
        ledger_path,
        ts_code="600206.SH",
        name="有研新材",
        price=30.58,
        quantity=100,
        buy_time="2026-05-15 10:31:00",
    )

    record_sell(
        ledger_path,
        trade_id=winning["trade_id"],
        price=6.05,
        quantity=1000,
        sell_time="2026-05-18 09:45:00",
    )
    record_sell(
        ledger_path,
        trade_id=losing["trade_id"],
        price=29.00,
        quantity=100,
        sell_time="2026-05-18 10:00:00",
    )

    ledger = load_ledger(ledger_path)
    trades = {trade["trade_id"]: trade for trade in ledger["trades"]}
    assert trades[winning["trade_id"]]["status"] == "closed"
    assert trades[winning["trade_id"]]["remaining_quantity"] == 0
    assert trades[winning["trade_id"]]["realized_pnl"] == 240.0
    assert trades[winning["trade_id"]]["return_pct"] == 4.13

    summary = summarize_closed_trades(ledger)
    assert summary == {
        "total_closed_trades": 2,
        "wins": 1,
        "losses": 1,
        "win_rate": 0.5,
        "average_return_pct": -0.52,
        "max_gain_pct": 4.13,
        "max_loss_pct": -5.17,
        "cumulative_realized_pnl": 82.0,
    }
