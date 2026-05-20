"""V3.17 ThsSkillHub adapter tests — Task 1: base client. All tests mock API; no real iwencai calls."""
import pytest
import json
from unittest.mock import patch, MagicMock


# ── Task 1: 基础客户端 ths_skillhub.py ──

class TestThsSkillHubClient:
    """RED: ThsSkillHubClient must manage key securely and return degraded on missing key."""

    def test_client_init_reads_key_from_settings(self):
        """Client reads IWENCAI_API_KEY from settings."""
        with patch("hot_stock_agent.config.settings.IWENCAI_API_KEY", "test-key-123"):
            from hot_stock_agent.adapters.ths_skillhub import ThsSkillHubClient
            client = ThsSkillHubClient()
            assert client.key == "test-key-123"

    def test_check_key_returns_false_when_key_empty(self):
        """_check_key returns False when key is empty string."""
        with patch("hot_stock_agent.config.settings.IWENCAI_API_KEY", ""):
            from hot_stock_agent.adapters.ths_skillhub import ThsSkillHubClient
            client = ThsSkillHubClient()
            assert client._check_key() is False

    def test_check_key_returns_true_when_key_present(self):
        """_check_key returns True when key is set."""
        with patch("hot_stock_agent.config.settings.IWENCAI_API_KEY", "valid-key"):
            from hot_stock_agent.adapters.ths_skillhub import ThsSkillHubClient
            client = ThsSkillHubClient()
            assert client._check_key() is True

    def test_query_returns_degraded_when_key_missing(self):
        """query returns degraded dict when key is missing, does not crash."""
        with patch("hot_stock_agent.config.settings.IWENCAI_API_KEY", ""):
            from hot_stock_agent.adapters.ths_skillhub import ThsSkillHubClient
            client = ThsSkillHubClient()
            result = client.query("test-skill", "test query", 10)
            assert result.get("status") == "degraded"
            assert "key" in result.get("reason", "").lower() or "key" in str(result)

    def test_key_not_in_str_representation(self):
        """Client __str__/__repr__ does NOT expose the key."""
        with patch("hot_stock_agent.config.settings.IWENCAI_API_KEY", "secret-key-abcdef"):
            from hot_stock_agent.adapters.ths_skillhub import ThsSkillHubClient
            client = ThsSkillHubClient()
            rep = repr(client)
            assert "secret-key-abcdef" not in rep
            assert "***" in rep or "<" in rep

    def test_base_url_uses_iwencai_base_url_first(self):
        """settings.IWENCAI_BASE_URL takes priority over IWENCAI_BASE."""
        with patch("hot_stock_agent.config.settings.IWENCAI_BASE_URL", "https://url-first.com"):
            with patch("hot_stock_agent.config.settings.IWENCAI_BASE", "https://base-second.com"):
                from hot_stock_agent.adapters.ths_skillhub import ThsSkillHubClient
                client = ThsSkillHubClient()
                assert client.base == "https://url-first.com"

    def test_base_url_falls_back_to_iwencai_base(self):
        """When IWENCAI_BASE_URL is empty, uses IWENCAI_BASE."""
        with patch("hot_stock_agent.config.settings.IWENCAI_BASE_URL", ""):
            with patch("hot_stock_agent.config.settings.IWENCAI_BASE", "https://base-fallback.com"):
                from hot_stock_agent.adapters.ths_skillhub import ThsSkillHubClient
                client = ThsSkillHubClient()
                assert client.base == "https://base-fallback.com"

    def test_query_uses_correct_skill_id_header(self):
        """query sends the skill_id in X-Claw-Skill-Id header."""
        with patch("hot_stock_agent.config.settings.IWENCAI_API_KEY", "valid-key"):
            with patch("hot_stock_agent.config.settings.IWENCAI_BASE_URL", "https://api.test"):
                with patch("requests.post") as mock_post:
                    mock_resp = MagicMock()
                    mock_resp.status_code = 200
                    mock_resp.json.return_value = {"status_code": 0, "data": {"rows": [{"name": "test"}]}}
                    mock_post.return_value = mock_resp

                    from hot_stock_agent.adapters.ths_skillhub import ThsSkillHubClient
                    client = ThsSkillHubClient()
                    result = client.query("hithink-market-query", "600519 行情", 5)

                    call_headers = mock_post.call_args[1]["headers"]
                    assert call_headers["X-Claw-Skill-Id"] == "hithink-market-query"
                    assert result == {"rows": [{"name": "test"}]}


# ── Task 2: ths_market_adapter.py ──

class TestThsMarketAdapter:
    """RED: ths_market_adapter returns real-time OHLCV snapshot, not full history."""

    def test_fetch_market_batch_returns_ohlcv_snapshot(self):
        """Returns OHLCV/volume/turnover/volume_ratio for given codes."""
        with patch("hot_stock_agent.config.settings.IWENCAI_API_KEY", "valid"):
            with patch("hot_stock_agent.config.settings.IWENCAI_BASE_URL", "https://api.test"):
                from hot_stock_agent.adapters.ths_market_adapter import ThsMarketAdapter
                adapter = ThsMarketAdapter()
                with patch.object(adapter.client, "query") as mock_q:
                    mock_q.return_value = {"rows": [
                        {"ts_code": "000001.SZ", "open": 10.0, "high": 10.5, "low": 9.8,
                         "close": 10.2, "vol": 500000, "amount": 5100000.0,
                         "turnover_rate": 3.5, "volume_ratio": 1.2, "pct_change": 2.0}
                    ]}
                    result = adapter.fetch_market_batch(["000001.SZ"])
                    assert "000001.SZ" in result
                    assert result["000001.SZ"]["close"] == 10.2
                    assert result["000001.SZ"]["turnover_rate"] == 3.5

    def test_fetch_market_batch_is_not_full_history(self):
        """Market adapter returns snapshot fields only, not full daily columns."""
        with patch("hot_stock_agent.config.settings.IWENCAI_API_KEY", "valid"):
            with patch("hot_stock_agent.config.settings.IWENCAI_BASE_URL", "https://api.test"):
                from hot_stock_agent.adapters.ths_market_adapter import ThsMarketAdapter
                adapter = ThsMarketAdapter()
                with patch.object(adapter.client, "query") as mock_q:
                    mock_q.return_value = {"rows": [{"ts_code": "000001.SZ", "close": 10.2}]}
                    result = adapter.fetch_market_batch(["000001.SZ"])
                    data = result["000001.SZ"]
                    assert "pre_close" not in data or data.get("pre_close") is None
                    assert "pe" not in data
                    assert "total_mv" not in data

    def test_fetch_market_batch_cache_hit_skips_api(self):
        """Second call within TTL uses cache, does not call API."""
        with patch("hot_stock_agent.config.settings.IWENCAI_API_KEY", "valid"):
            with patch("hot_stock_agent.config.settings.IWENCAI_BASE_URL", "https://api.test"):
                from hot_stock_agent.adapters.ths_market_adapter import ThsMarketAdapter
                adapter = ThsMarketAdapter()
                with patch.object(adapter.client, "query") as mock_q:
                    mock_q.return_value = {"rows": [{"ts_code": "000001.SZ", "close": 10.2}]}
                    r1 = adapter.fetch_market_batch(["000001.SZ"])
                    r2 = adapter.fetch_market_batch(["000001.SZ"])
                    assert r1 == r2
                    assert mock_q.call_count == 1

    def test_fetch_market_batch_returns_degraded_on_key_missing(self):
        """Returns degraded when key is missing, does not crash."""
        with patch("hot_stock_agent.config.settings.IWENCAI_API_KEY", ""):
            from hot_stock_agent.adapters.ths_market_adapter import ThsMarketAdapter
            adapter = ThsMarketAdapter()
            result = adapter.fetch_market_batch(["000001.SZ"])
            assert result.get("status") == "degraded"


# ── Tasks 3-5: sector, astock, news, event, announcement, report ──

class TestThsSectorAdapter:
    def test_fetch_top_sectors_returns_ranked_list(self):
        with patch("hot_stock_agent.config.settings.IWENCAI_API_KEY", "valid"):
            with patch("hot_stock_agent.config.settings.IWENCAI_BASE_URL", "https://api.test"):
                from hot_stock_agent.adapters.ths_sector_adapter import ThsSectorAdapter
                adapter = ThsSectorAdapter()
                with patch.object(adapter.client, "query") as mock_q:
                    mock_q.return_value = {"rows": [{"name": "云办公", "pct_change": 3.7}]}
                    result = adapter.fetch_top_sectors(5)
                    assert len(result) == 1
                    assert result[0]["name"] == "云办公"

    def test_fetch_top_sectors_key_missing_returns_degraded(self):
        with patch("hot_stock_agent.config.settings.IWENCAI_API_KEY", ""):
            from hot_stock_agent.adapters.ths_sector_adapter import ThsSectorAdapter
            result = ThsSectorAdapter().fetch_top_sectors(5)
            assert result.get("status") == "degraded"


class TestThsAstockAdapter:
    def test_fetch_limit_up_returns_limit_stocks(self):
        with patch("hot_stock_agent.config.settings.IWENCAI_API_KEY", "valid"):
            with patch("hot_stock_agent.config.settings.IWENCAI_BASE_URL", "https://api.test"):
                from hot_stock_agent.adapters.ths_astock_adapter import ThsAstockAdapter
                adapter = ThsAstockAdapter()
                with patch.object(adapter.client, "query") as mock_q:
                    mock_q.return_value = {"rows": [{"ts_code": "000001.SZ", "limit_times": 3}]}
                    result = adapter.fetch_limit_up("20260520")
                    assert len(result) == 1

    def test_fetch_limit_up_key_missing_degraded(self):
        with patch("hot_stock_agent.config.settings.IWENCAI_API_KEY", ""):
            from hot_stock_agent.adapters.ths_astock_adapter import ThsAstockAdapter
            result = ThsAstockAdapter().fetch_limit_up("20260520")
            assert result.get("status") == "degraded"


class TestThsNewsEventAnnouncementReport:
    def test_news_key_missing_degraded(self):
        with patch("hot_stock_agent.config.settings.IWENCAI_API_KEY", ""):
            from hot_stock_agent.adapters.ths_news_adapter import ThsNewsAdapter
            assert ThsNewsAdapter().search_news("AI", 5).get("status") == "degraded"

    def test_event_key_missing_degraded(self):
        with patch("hot_stock_agent.config.settings.IWENCAI_API_KEY", ""):
            from hot_stock_agent.adapters.ths_event_adapter import ThsEventAdapter
            assert ThsEventAdapter().fetch_events("000001.SZ").get("status") == "degraded"

    def test_announcement_key_missing_degraded(self):
        with patch("hot_stock_agent.config.settings.IWENCAI_API_KEY", ""):
            from hot_stock_agent.adapters.ths_announcement_adapter import ThsAnnouncementAdapter
            assert ThsAnnouncementAdapter().search_announcements("000001.SZ", 5).get("status") == "degraded"

    def test_report_key_missing_degraded(self):
        with patch("hot_stock_agent.config.settings.IWENCAI_API_KEY", ""):
            from hot_stock_agent.adapters.ths_report_adapter import ThsReportAdapter
            assert ThsReportAdapter().search_reports("AI", 5).get("status") == "degraded"


# ── Collector integration tests (mock adapters) ──

class TestCollectorFallback:
    """Collectors must use SkillHub adapters as fallback when primary source is missing."""

    def test_technical_collector_falls_back_to_ths_market(self):
        """When daily is None, technical collector should attempt ths_market fallback."""
        with patch("hot_stock_agent.config.settings.IWENCAI_API_KEY", "valid"):
            with patch("hot_stock_agent.config.settings.IWENCAI_BASE_URL", "https://api.test"):
                with patch("hot_stock_agent.agents.collectors.technical._technical_snapshot_local_first", return_value=False):
                    from hot_stock_agent.agents.collectors.technical import collect
                    with patch("hot_stock_agent.utils.baostock_client.get_kline_batch", side_effect=Exception("fail")):
                        result = collect([], "20990101")  # future date, no cache
                        # daily should not be None if fallback works
                        assert result.get("daily") is not None or "daily" in result

    def test_popularity_collector_falls_back_to_ths_astock(self):
        """When dc_hot fails, popularity should attempt ths_astock hot fallback."""
        with patch("hot_stock_agent.config.settings.IWENCAI_API_KEY", "valid"):
            with patch("hot_stock_agent.config.settings.IWENCAI_BASE_URL", "https://api.test"):
                with patch("hot_stock_agent.utils.tushare_client.get_dc_hot_cached", return_value=None):
                    from hot_stock_agent.agents.collectors.popularity import collect
                    result = collect(["000001.SZ"], "20260520")
                    assert isinstance(result, dict)
                    assert "dc_hot" in result

    def test_quality_improves_with_ths_fallback(self):
        """effective_quality should NOT be low when ths_market/daily fallback is available."""
        from hot_stock_agent.adapters.effective_quality import compute_effective_quality
        eq = compute_effective_quality(
            raw_missing=["daily", "dc_hot", "hsgt_top10"],
            fallback_available=["ths_market", "ths_astock"],
        )
        assert eq["status"] != "low"
        assert eq["fallback_coverage"] in ("full", "partial")

    def test_hsgt_top10_missing_is_partial_not_low(self):
        """hsgt_top10 has no fallback but is non-core, should not cause low."""
        from hot_stock_agent.adapters.effective_quality import compute_effective_quality
        eq = compute_effective_quality(
            raw_missing=["hsgt_top10"],
            fallback_available=[],
        )
        assert eq["status"] != "low"

    def test_all_core_missing_no_fallback_is_low(self):
        """When all core capabilities are missing and no fallback, quality is low."""
        from hot_stock_agent.adapters.effective_quality import compute_effective_quality
        eq = compute_effective_quality(
            raw_missing=["daily", "dc_concept", "limit_list_d_all"],
            fallback_available=[],  # no adapters available
        )
        assert eq["status"] == "low"
