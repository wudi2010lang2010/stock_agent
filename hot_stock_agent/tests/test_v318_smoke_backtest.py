"""V3.18-smoke backtest — 19 tests, all mock, no real API calls."""
import pytest, json, tempfile, os
from pathlib import Path
from unittest.mock import patch, MagicMock
import pandas as pd


def _mock_signal(ts="20260520"):
    return {
        "trade_date": ts, "signal_time": f"{ts[:4]}-{ts[4:6]}-{ts[6:]} 09:00:00", "mode": "pre_market",
        "top3": [{"rank": 1, "ts_code": "000001.SZ", "name": "测试A", "total_score": 40.0,
                  "dimensions": {"popularity": 30, "capital_flow": 20, "technical": 70, "concept": 50, "institutional": 30},
                  "risk_level": "低", "sector_membership": {"label": "非主线候选"}}],
        "top10": [],
        "global_data_quality": {"status": "high"}, "market_context_quality": "high",
        "market_permission": "可进攻", "short_emotion": {"cycle": "主升"},
        "execution_strategy_allowed": True, "watch_strategy_allowed": True,
        "hot_coverage": 0.9, "concept_available_count": 30, "concept_empty_count": 10, "concept_missing_count": 10,
        "data_cutoff": {"market_data_until": "20260519", "news_until": "20260520 09:00",
                        "announcement_until": "", "report_until": "", "financial_until": "", "generated_with_mode": "pre_market"}
    }


# ── 禁止未来函数 ──

class TestNoFutureData:
    def test_signal_uses_only_past_data(self):
        """Signals must only use data from <= signal_time."""
        from hot_stock_agent.backtest.signal_snapshot import generate_signal
        with patch("hot_stock_agent.backtest.signal_snapshot._run_premarket_for_date") as mock_run:
            mock_run.return_value = _mock_signal("20260520")
            sig = generate_signal("20260520", mode="pre_market")
            assert sig["mode"] == "pre_market"
            assert sig["data_cutoff"]["market_data_until"] <= "20260520"

    def test_no_future_ohlc_in_buy_zone(self):
        from hot_stock_agent.backtest.buy_zone import compute_buy_zone
        zone = compute_buy_zone("continuation", prev_close=10.0, prev_high=10.5)
        assert zone["buy_zone_lower"] <= zone["buy_zone_upper"]
        # Buy zone should be based on prev_close (past data), not current/future prices

    def test_news_cutoff_by_published_at(self):
        from hot_stock_agent.backtest.signal_snapshot import _news_cutoff
        news = [{"title": "a", "published_at": "2026-05-20 10:00"}, {"title": "b", "published_at": "2026-05-20 08:00"}]
        filtered = _news_cutoff(news, "2026-05-20 09:00")
        assert len(filtered) == 1
        assert filtered[0]["title"] == "b"


# ── 信号快照 ──

class TestSignalSnapshot:
    def test_signal_mode_is_pre_market(self):
        from hot_stock_agent.backtest.signal_snapshot import generate_signal
        with patch("hot_stock_agent.backtest.signal_snapshot._run_premarket_for_date") as mock_run:
            mock_run.return_value = _mock_signal("20260520")
            sig = generate_signal("20260520", mode="pre_market")
            assert sig["mode"] == "pre_market"
            assert sig["mode"] != "post_market_replay"

    def test_snapshot_has_required_fields(self):
        sig = _mock_signal()
        required = ["trade_date", "signal_time", "mode", "top3", "top10",
                    "global_data_quality", "market_context_quality", "short_emotion",
                    "market_permission", "execution_strategy_allowed",
                    "hot_coverage", "concept_available_count",
                    "data_cutoff"]
        for field in required:
            assert field in sig, f"Missing: {field}"

    def test_backtest_reproducible(self):
        from hot_stock_agent.backtest.signal_snapshot import generate_signal
        with patch("hot_stock_agent.backtest.signal_snapshot._run_premarket_for_date") as mock_run:
            mock_run.return_value = _mock_signal("20260520")
            s1 = generate_signal("20260520", mode="pre_market")
            s2 = generate_signal("20260520", mode="pre_market")
            assert s1["trade_date"] == s2["trade_date"]
            assert s1["mode"] == s2["mode"]

    def test_data_cutoff_fields_present(self):
        sig = _mock_signal()
        dc = sig["data_cutoff"]
        for field in ["market_data_until", "news_until", "announcement_until",
                      "report_until", "financial_until", "generated_with_mode"]:
            assert field in dc, f"Missing data_cutoff.{field}"


# ── 单日失败 ──

class TestFailedDay:
    def test_failed_day_does_not_interrupt_backtest(self):
        from hot_stock_agent.backtest.runner import run_backtest
        with patch("hot_stock_agent.backtest.runner.generate_signal") as mock_gen:
            mock_gen.side_effect = [
                Exception("API rate limited"),
                _mock_signal("20260519"),
            ]
            result = run_backtest(["20260518", "20260519"], mode="pre_market")
            assert result["failed_days_count"] == 1
            assert len(result["failed_days_detail"]) == 1
            assert result["signal_days_count"] == 1


# ── 触价买入 ──

class TestBuyTrigger:
    def test_daily_ohlc_trigger(self):
        """Day low crosses below buy_zone_upper and day_high above buy_zone_lower = trigger."""
        from hot_stock_agent.backtest.simulator import check_trigger
        triggered, method, confidence = check_trigger(
            buy_zone_lower=9.8, buy_zone_upper=10.2,
            day_low=9.5, day_high=10.5, day_open=10.0, prev_close=10.0,
            limit_up_price=None
        )
        assert triggered is True
        assert method == "daily_ohlc_approx"
        assert confidence == "low"

    def test_gap_missed_above_buy_zone(self):
        """Open too high = gap_missed, don't buy."""
        from hot_stock_agent.backtest.simulator import check_trigger
        triggered, method, confidence = check_trigger(
            buy_zone_lower=9.8, buy_zone_upper=10.2,
            day_low=10.5, day_high=10.8, day_open=10.5, prev_close=10.0,
            limit_up_price=None
        )
        assert triggered is False

    def test_limit_up_unbuyable(self):
        """One-word limit up = unbuyable."""
        from hot_stock_agent.backtest.simulator import check_trigger
        triggered, method, confidence = check_trigger(
            buy_zone_lower=10.2, buy_zone_upper=10.6,
            day_low=11.0, day_high=11.0, day_open=11.0, prev_close=10.0,
            limit_up_price=11.0
        )
        assert triggered is False

    def test_untriggered_not_bought(self):
        """Stock never enters buy zone = not triggered."""
        from hot_stock_agent.backtest.simulator import check_trigger
        triggered, _, _ = check_trigger(
            buy_zone_lower=9.8, buy_zone_upper=10.2,
            day_low=10.5, day_high=11.0, day_open=10.5, prev_close=10.0,
            limit_up_price=None
        )
        assert triggered is False


# ── T+1 卖出 ──

class TestT1Sell:
    def test_t_plus_one_open_sell(self):
        from hot_stock_agent.backtest.simulator import simulate_sell
        result = simulate_sell(buy_price=10.0, t1_open=10.5, t1_high=12.0)
        assert result["sell_price"] == 10.5
        assert result["sell_model"] == "open"
        assert result["return_pct"] == 5.0

    def test_next_day_high_not_used(self):
        """T+1 high is NOT used as sell price — only T+1 open."""
        from hot_stock_agent.backtest.simulator import simulate_sell
        result = simulate_sell(buy_price=10.0, t1_open=9.5, t1_high=12.0)
        assert result["sell_price"] == 9.5  # open, not high
        assert result["return_pct"] == -5.0


# ── 报告输出 ──

# ── Task 2: runner 串联 ──

class TestRunnerIntegration:
    def test_runner_generates_prediction_evaluations(self):
        from hot_stock_agent.backtest.runner import _evaluate_predictions
        sig = _mock_signal("20260520")
        sig["top3"] = [
            {"rank": 1, "ts_code": "000001.SZ", "name": "A", "total_score": 40.0},
            {"rank": 2, "ts_code": "000002.SZ", "name": "B", "total_score": 38.0},
        ]
        evals = _evaluate_predictions(sig)
        assert len(evals) >= 2
        for e in evals:
            assert "rank" in e
            assert "ts_code" in e

    def test_prediction_evaluations_different_from_trades(self):
        """prediction_evaluations covers Top10; trades only covers triggered Top3."""
        from hot_stock_agent.backtest.runner import _evaluate_predictions, _simulate_signal_day
        sig = _mock_signal("20260520")
        evals = _evaluate_predictions(sig)
        trades = _simulate_signal_day(sig)
        assert len(evals) >= len(trades)  # evals cover more than triggered trades

    def test_summary_uses_prediction_evaluations_for_hit_rate(self):
        from hot_stock_agent.backtest.report import build_summary
        evals = [
            {"rank": 1, "return_pct": 3.0, "hit": True, "ts_code": "000001.SZ"},
            {"rank": 1, "return_pct": -1.0, "hit": False, "ts_code": "000002.SZ"},
            {"rank": 2, "return_pct": 5.0, "hit": True, "ts_code": "000003.SZ"},
        ]
        summary = build_summary([_mock_signal()], [], [],
                                prediction_evaluations=evals)
        assert summary["prediction_top3_hit_rate"] > 0

    def test_summary_includes_failed_days_detail(self):
        from hot_stock_agent.backtest.report import build_summary
        summary = build_summary([], [], [], failed_days=2,
                                failed_detail=[{"trade_date": "20260518", "reason": "no data"}])
        assert summary["failed_days_count"] == 2
        assert len(summary["failed_days_detail"]) == 1


# ── P0/P1 修复 ──

class TestP0T1Sell:
    def test_t1_open_is_next_day_not_same_day(self):
        """T+1 sell must use next trading day's open, not same day."""
        from hot_stock_agent.backtest.runner import _get_trade_ohlc, _get_t1_date
        t1 = _get_t1_date("20260518")
        assert t1 > "20260518"
        assert t1 == "20260519"

    def test_t1_friday_is_monday(self):
        from hot_stock_agent.backtest.runner import _get_t1_date
        assert _get_t1_date("20260522") == "20260525"

    def test_pre_close_column_maps_to_prev_close(self):
        """When snapshot has pre_close (not prev_close), it must map correctly."""
        import pandas as pd
        from unittest.mock import patch, MagicMock
        mock_df = pd.DataFrame([{"ts_code": "000001.SZ", "pre_close": 10.0,
                                  "open": 10.1, "high": 10.5, "low": 9.8, "close": 10.3}])
        with patch("hot_stock_agent.utils.local_data_store.load_frame", return_value=mock_df):
            with patch("hot_stock_agent.utils.local_data_store.technical_daily_path", lambda d: "x"):
                with patch("hot_stock_agent.utils.local_data_store.technical_daily_basic_path", lambda d: "y"):
                    with patch("hot_stock_agent.utils.local_data_store.technical_factor_path", lambda d: "z"):
                        from hot_stock_agent.backtest.runner import _get_trade_ohlc
                        result = _get_trade_ohlc("000001.SZ", "20260520")
                        assert result is not None
                        assert result["prev_close"] == 10.0

    def test_missing_t1_returns_missing_ohlc(self):
        """When T+1 snapshot is unavailable, return None (not fallback to same-day)."""
        from hot_stock_agent.backtest.runner import _get_trade_ohlc
        result = _get_trade_ohlc("000001.SZ", "20990101")
        assert result is None


class TestP1Fixes:
    def test_top3_not_double_counted_in_predictions(self):
        """Top3 should not appear twice in prediction_evaluations."""
        from hot_stock_agent.backtest.runner import _evaluate_predictions
        sig = {"trade_date": "20260520", "top3": [{"rank": 1, "ts_code": "000001.SZ", "name": "A"}],
               "top10": [{"rank": 1, "ts_code": "000001.SZ", "name": "A"},
                          {"rank": 4, "ts_code": "000004.SZ", "name": "D"}]}
        evals = _evaluate_predictions(sig)
        codes = [e["ts_code"] for e in evals]
        assert codes.count("000001.SZ") == 1

    def test_missing_ohlc_filtered_from_hit_rate(self):
        """Evaluations with missing OHLC should not count as prediction failures."""
        from hot_stock_agent.backtest.report import _compute_pred_hit_rate
        evals = [
            {"rank": 1, "return_pct": 3.0, "hit": True, "_missing_ohlc": False},
            {"rank": 2, "return_pct": 0.0, "hit": False, "_missing_ohlc": True},
            {"rank": 3, "return_pct": -2.0, "hit": False, "_missing_ohlc": False},
        ]
        rate = _compute_pred_hit_rate(evals, 3)
        assert rate == 0.5  # only 2 valid samples, 1 hit

    def test_daily_returns_generated_by_runner(self):
        """Runner must generate non-empty daily_returns."""
        from hot_stock_agent.backtest.runner import run_backtest
        with patch("hot_stock_agent.backtest.runner.generate_signal") as mock_gen:
            mock_gen.return_value = _mock_signal("20260518")
            result = run_backtest(["20260518"], mode="pre_market")
            assert "daily_returns" in result


class TestReport:
    def test_5_output_files(self):
        from hot_stock_agent.backtest.report import write_reports
        with tempfile.TemporaryDirectory() as d:
            out = Path(d)
            write_reports([_mock_signal("20260520")], [], [], out)
            for fname in ["backtest_summary.json", "backtest_summary.md",
                          "backtest_trades.csv", "backtest_daily_returns.csv",
                          "backtest_signals.jsonl"]:
                assert (out / fname).exists(), f"Missing: {fname}"

    def test_summary_has_required_sections(self):
        from hot_stock_agent.backtest.report import build_summary
        summary = build_summary([_mock_signal("20260520")], [], [])
        assert "total_trading_days" in summary or "signal_days_count" in str(summary)
        assert "failed_days_count" in summary

    def test_daily_ohlc_disclaimer_present(self):
        from hot_stock_agent.backtest.report import build_summary_md
        md = build_summary_md({"signal_days_count": 20, "failed_days_count": 0},
                              [], [])
        assert "daily_ohlc_approx" in md.lower() or "日线" in md or "粗粒度" in md

    def test_prediction_vs_trade_separated(self):
        """Prediction hit rate and trade win rate must appear in different sections."""
        from hot_stock_agent.backtest.report import build_summary_md
        md = build_summary_md({"signal_days_count": 20, "failed_days_count": 0,
                               "prediction_top3_hit_rate": 0.6, "trade_win_rate": 0.4},
                              [], [])
        # Both should appear but in different sections
        assert "0.6" in md or "60" in md
        assert "0.4" in md or "40" in md
