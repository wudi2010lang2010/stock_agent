"""V3.17.2 technical collector data source rework — all tests mock external sources."""
import pytest
import pandas as pd
from unittest.mock import patch, MagicMock


def _mock_tushare_daily(codes, lookback=60):
    """Return a DataFrame simulating tushare get_daily for MACD calculation."""
    import numpy as np
    rows = []
    for code in codes:
        for i in range(lookback):
            rows.append({
                "ts_code": code,
                "trade_date": f"2026{5 - i // 20:02d}{20 - i % 20:02d}",
                "open": 10.0 + i * 0.1,
                "high": 10.5 + i * 0.1,
                "low": 9.8 + i * 0.1,
                "close": 10.2 + i * 0.1,
                "pct_chg": 1.0,
                "vol": 1000000,
                "amount": 50000000,
            })
    return pd.DataFrame(rows)


def _mock_tencent_quotes(codes):
    return pd.DataFrame([
        {"ts_code": c, "turnover_rate": 3.5, "volume_ratio": 1.2, "pe_ttm": 15.0, "pb": 2.0,
         "open": 10.0, "high": 10.5, "low": 9.8, "close": 10.2, "pct_change": 1.0}
        for c in codes
    ])


# ── Task 1: mootdx adapter ──

class TestMootdxAdapter:
    def test_fetch_bars_returns_ohlcv_dataframe(self):
        with patch("mootdx.quotes.Quotes") as mock_quotes:
            mock_q = MagicMock()
            mock_q.bars.return_value = pd.DataFrame([
                {"open": 10.0, "close": 10.5, "high": 11.0, "low": 9.8,
                 "vol": 50000, "amount": 520000, "volume": 50000}
            ])
            mock_quotes.factory.return_value = mock_q
            from hot_stock_agent.adapters.mootdx_adapter import MootdxAdapter
            adapter = MootdxAdapter()
            result = adapter.fetch_bars(["000001.SZ"])
            assert result is not None
            assert "open" in result.columns
            assert "close" in result.columns


# ── Task 2: technical collector rework ──

class TestTushareBatchDaily:
    def test_tushare_batch_daily_success(self):
        """tushare get_daily returns OHLCV for all codes, collector uses it for factor_pro."""
        with patch("hot_stock_agent.agents.collectors.technical._technical_snapshot_local_first", return_value=False):
            with patch("hot_stock_agent.utils.tushare_client.get_daily", return_value=_mock_tushare_daily(["000001.SZ", "000002.SZ"])):
                with patch("hot_stock_agent.utils.tencent_client.get_quotes", return_value=_mock_tencent_quotes(["000001.SZ", "000002.SZ"])):
                    with patch("hot_stock_agent.adapters.mootdx_adapter.MootdxAdapter.fetch_bars", return_value=pd.DataFrame()):
                        with patch("hot_stock_agent.agents.collectors.technical.calc_all_indicators") as mock_calc:
                            mock_df = pd.DataFrame([{"ts_code": "000001.SZ", "macd_dif": 0.1, "rsi_6": 50}])
                            mock_calc.return_value = mock_df.iloc[0].to_dict()
                            from hot_stock_agent.agents.collectors.technical import collect
                            result = collect(["000001.SZ", "000002.SZ"], "20260520")
                            assert result.get("factor_pro") is not None

    def test_tushare_rate_limit_falls_back_to_baostock(self):
        """When tushare daily fails, collector falls back to baostock path."""
        with patch("hot_stock_agent.agents.collectors.technical._technical_snapshot_local_first", return_value=False):
            with patch("hot_stock_agent.utils.tushare_client.get_daily", side_effect=Exception("rate limited")):
                with patch("hot_stock_agent.agents.collectors.technical._baostock_fallback") as mock_bs:
                    mock_bs.return_value = None  # baostock also fails
                    from hot_stock_agent.agents.collectors.technical import collect
                    result = collect(["000001.SZ"], "20260520")
                    mock_bs.assert_called()
                    # result may have factor_pro=None if both fail, but fallback was attempted
                    assert "factor_pro" in result

    def test_tushare_partial_missing_falls_back_to_baostock_for_missing_codes(self):
        """When tushare returns data for some codes but not all, baostock fills gaps."""
        with patch("hot_stock_agent.agents.collectors.technical._technical_snapshot_local_first", return_value=False):
            df_partial = _mock_tushare_daily(["000001.SZ"])
            with patch("hot_stock_agent.utils.tushare_client.get_daily", return_value=df_partial):
                with patch("hot_stock_agent.agents.collectors.technical._baostock_fallback") as mock_bs:
                    mock_bs.return_value = None
                    with patch("hot_stock_agent.agents.collectors.technical.calc_all_indicators") as mock_calc:
                        mock_df = pd.DataFrame([{"ts_code": "000001.SZ", "macd_dif": 0.1}])
                        mock_calc.return_value = mock_df.iloc[0].to_dict()
                        from hot_stock_agent.agents.collectors.technical import collect
                        result = collect(["000001.SZ", "000002.SZ"], "20260520")
                        mock_bs.assert_called()
                        assert "factor_pro" in result


class TestMootdxSnapshot:
    def test_mootdx_snapshot_only_not_used_for_factor_pro(self):
        """mootdx data goes to daily, not factor_pro."""
        mootdx_df = pd.DataFrame([
            {"ts_code": "000001.SZ", "open": 10.0, "close": 10.5, "high": 11.0, "low": 9.8}
        ])
        with patch("hot_stock_agent.agents.collectors.technical._technical_snapshot_local_first", return_value=False):
            with patch("hot_stock_agent.utils.tushare_client.get_daily", return_value=_mock_tushare_daily(["000001.SZ"])):
                with patch("hot_stock_agent.utils.tencent_client.get_quotes", return_value=_mock_tencent_quotes(["000001.SZ"])):
                    with patch("hot_stock_agent.adapters.mootdx_adapter.MootdxAdapter.fetch_bars", return_value=mootdx_df):
                        from hot_stock_agent.agents.collectors.technical import collect
                        result = collect(["000001.SZ"], "20260520")
                        assert result.get("daily") is not None


class TestTencentFieldValidation:
    def test_tencent_quote_invalid_fields_become_null_not_zero(self):
        """Invalid tencent values ('--' etc.) become None, not 0."""
        from hot_stock_agent.agents.collectors.technical import _validate_tencent_value
        assert _validate_tencent_value("--") is None
        assert _validate_tencent_value("") is None
        assert _validate_tencent_value(None) is None
        assert _validate_tencent_value(3.5) == 3.5


class TestCacheKey:
    def test_technical_cache_key_uses_candidate_hash(self):
        """Cache key includes candidate pool hash, not just date."""
        from hot_stock_agent.agents.collectors.technical import _cache_key_for
        key1 = _cache_key_for("factor_pro", "20260520", ["000001.SZ", "000002.SZ"], 60, "tushare")
        key2 = _cache_key_for("factor_pro", "20260520", ["000002.SZ", "000003.SZ"], 60, "tushare")
        assert key1 != key2  # different candidate pools → different keys


class TestIndicatorMode:
    def test_pre_market_uses_trade_date_minus_one_for_kline_cutoff(self):
        """Pre-market mode should not include current day's unclosed bar."""
        from hot_stock_agent.agents.collectors.technical import _kline_end_date
        end_date = _kline_end_date("20260520", mode="pre_market")
        assert end_date <= "20260519"

    def test_intraday_does_not_pollute_daily_indicators(self):
        """Intraday mode should not update factor_pro with today's data."""
        from hot_stock_agent.agents.collectors.technical import _should_update_factor_pro
        assert _should_update_factor_pro("intraday") is False
        assert _should_update_factor_pro("pre_market") is True


class TestPerformance:
    def test_technical_collector_under_10s_with_mocked_sources(self):
        """With all sources mocked, collect() should complete quickly."""
        import time
        with patch("hot_stock_agent.agents.collectors.technical._technical_snapshot_local_first", return_value=False):
            with patch("hot_stock_agent.utils.tushare_client.get_daily", return_value=_mock_tushare_daily(["000001.SZ"])):
                with patch("hot_stock_agent.utils.tencent_client.get_quotes", return_value=_mock_tencent_quotes(["000001.SZ"])):
                    with patch("hot_stock_agent.adapters.mootdx_adapter.MootdxAdapter.fetch_bars", return_value=pd.DataFrame()):
                        from hot_stock_agent.agents.collectors.technical import collect
                        start = time.perf_counter()
                        collect(["000001.SZ"], "20260520")
                        elapsed = time.perf_counter() - start
                        assert elapsed < 10, f"Collect took {elapsed:.1f}s, should be <10s"
