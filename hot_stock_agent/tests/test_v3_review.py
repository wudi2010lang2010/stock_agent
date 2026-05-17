from hot_stock_agent.main import (
    build_standard_timepoint_review_lines,
    build_real_trade_statistics_lines,
    build_trade_discipline_review_lines,
    calculate_review_metrics,
)


def test_calculate_review_metrics_top5_top10_and_average():
    predictions = [{"ts_code": f"00000{i}.SZ"} for i in range(1, 11)]
    pct_map = {
        "000001.SZ": 1.0,
        "000002.SZ": -1.0,
        "000003.SZ": 2.0,
        "000004.SZ": -2.0,
        "000005.SZ": 3.0,
        "000006.SZ": 0.5,
        "000007.SZ": -0.5,
        "000008.SZ": 1.5,
        "000009.SZ": -3.5,
        "0000010.SZ": 4.0,
    }

    metrics = calculate_review_metrics(predictions, pct_map, hot_overlap=4)

    assert metrics["top5_positive_rate"] == 0.6
    assert metrics["top10_positive_rate"] == 0.6
    assert metrics["hot_overlap_rate"] == 0.4
    assert metrics["drop_over_3_count"] == 1


def test_build_real_trade_statistics_lines_uses_closed_trades_only():
    ledger = {
        "version": 1,
        "trades": [
            {
                "trade_id": "20260515103000-601678.SH-1",
                "ts_code": "601678.SH",
                "name": "滨化股份",
                "status": "closed",
                "return_pct": 4.13,
                "realized_pnl": 240.0,
            },
            {
                "trade_id": "20260515103100-600206.SH-1",
                "ts_code": "600206.SH",
                "name": "有研新材",
                "status": "closed",
                "return_pct": -5.17,
                "realized_pnl": -158.0,
            },
            {
                "trade_id": "20260515103200-603000.SH-1",
                "ts_code": "603000.SH",
                "name": "未平仓",
                "status": "open",
                "return_pct": 9.99,
                "realized_pnl": 999.0,
            },
        ],
    }

    lines = build_real_trade_statistics_lines(ledger)
    text = "\n".join(lines)

    assert "## 真实交易统计" in text
    assert "累计闭合交易：2 笔" in text
    assert "真实交易胜率：50.0%" in text
    assert "累计已实现盈亏：+82.00" in text
    assert "最近 5 笔胜率：50.0%" in text
    assert "未平仓" not in text


def test_build_trade_discipline_review_lines_marks_stop_loss_cases():
    ledger = {
        "version": 1,
        "trades": [
            {
                "trade_id": "T1",
                "ts_code": "601678.SH",
                "name": "滨化股份",
                "status": "closed",
                "return_pct": -5.17,
                "realized_pnl": -158.0,
                "sells": [{"reason": "纪律止损"}],
            },
            {
                "trade_id": "T2",
                "ts_code": "600206.SH",
                "name": "有研新材",
                "status": "closed",
                "return_pct": -6.20,
                "realized_pnl": -300.0,
                "sells": [{"reason": "扛一扛"}],
            },
        ],
    }

    lines = build_trade_discipline_review_lines(ledger)
    text = "\n".join(lines)

    assert "## 交易纪律复盘" in text
    assert "执行止损" in text
    assert "违反 -5% 纪律" in text
    assert "滨化股份" in text
    assert "有研新材" in text


def test_build_standard_timepoint_review_lines_lists_existing_snapshots(tmp_path):
    (tmp_path / "intraday_0930.json").write_text("{}", encoding="utf-8")
    (tmp_path / "intraday_1030.json").write_text("{}", encoding="utf-8")
    (tmp_path / "intraday_1115.json").write_text("{}", encoding="utf-8")

    lines = build_standard_timepoint_review_lines(tmp_path)
    text = "\n".join(lines)

    assert "## 标准时间点链路" in text
    assert "09:30：开盘检查" in text
    assert "10:30：上午确认" in text
    assert "11:15：自定义盘中检查" in text
    assert "13:30" not in text
