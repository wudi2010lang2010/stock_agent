import sys

from hot_stock_agent import main as app
from hot_stock_agent.config import settings
from hot_stock_agent.trading.ledger import load_ledger


def test_buy_mode_records_trade_to_configured_ledger(tmp_path, monkeypatch, capsys):
    ledger_path = tmp_path / "trades.json"
    monkeypatch.setattr(settings, "LEDGER_FILE", ledger_path)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "main.py",
            "--mode",
            "buy",
            "--code",
            "601678.SH",
            "--name",
            "滨化股份",
            "--price",
            "5.81",
            "--quantity",
            "1000",
            "--reason",
            "Top3 低仓试错",
            "--trade-time",
            "2026-05-15 10:30:00",
        ],
    )

    app.main()

    output = capsys.readouterr().out
    ledger = load_ledger(ledger_path)
    assert "买入已登记" in output
    assert "20260515103000-601678.SH-1" in output
    assert ledger["trades"][0]["name"] == "滨化股份"
    assert ledger["trades"][0]["status"] == "open"


def test_positions_mode_prints_open_trade_names(tmp_path, monkeypatch, capsys):
    ledger_path = tmp_path / "trades.json"
    monkeypatch.setattr(settings, "LEDGER_FILE", ledger_path)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "main.py",
            "--mode",
            "buy",
            "--code",
            "601678.SH",
            "--name",
            "滨化股份",
            "--price",
            "5.81",
            "--quantity",
            "1000",
            "--trade-time",
            "2026-05-15 10:30:00",
        ],
    )
    app.main()
    capsys.readouterr()

    monkeypatch.setattr(sys, "argv", ["main.py", "--mode", "positions"])
    app.main()

    output = capsys.readouterr().out
    assert "当前持仓" in output
    assert "601678.SH" in output
    assert "滨化股份" in output
    assert "1000" in output


def test_sell_mode_closes_trade(tmp_path, monkeypatch, capsys):
    ledger_path = tmp_path / "trades.json"
    monkeypatch.setattr(settings, "LEDGER_FILE", ledger_path)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "main.py",
            "--mode",
            "buy",
            "--code",
            "601678.SH",
            "--name",
            "滨化股份",
            "--price",
            "5.81",
            "--quantity",
            "1000",
            "--trade-time",
            "2026-05-15 10:30:00",
        ],
    )
    app.main()
    capsys.readouterr()

    monkeypatch.setattr(
        sys,
        "argv",
        [
            "main.py",
            "--mode",
            "sell",
            "--trade-id",
            "20260515103000-601678.SH-1",
            "--price",
            "6.05",
            "--quantity",
            "1000",
            "--reason",
            "纪律止盈",
            "--trade-time",
            "2026-05-18 09:45:00",
        ],
    )
    app.main()

    output = capsys.readouterr().out
    trade = load_ledger(ledger_path)["trades"][0]
    assert "卖出已登记" in output
    assert trade["status"] == "closed"
    assert trade["realized_pnl"] == 240.0
