from hot_stock_agent.utils.news_client import dedupe_news, fetch_stock_news, filter_news_before


def test_dedupe_news_removes_same_title_and_time():
    items = [
        {"title": "A", "published_at": "2026-05-15 09:00:00"},
        {"title": "A", "published_at": "2026-05-15 09:00:00"},
        {"title": "B", "published_at": "2026-05-15 09:01:00"},
    ]

    result = dedupe_news(items)

    assert [item["title"] for item in result] == ["A", "B"]


def test_fetch_stock_news_normalizes_symbol(monkeypatch):
    import pandas as pd
    from hot_stock_agent.utils import news_client

    captured = {}

    def fake_stock_news_em(symbol):
        captured["symbol"] = symbol
        return pd.DataFrame([
            {
                "新闻标题": "测试新闻",
                "新闻内容": "测试内容",
                "发布时间": "2026-05-15 09:00:00",
                "文章来源": "东方财富",
                "新闻链接": "https://example.com",
            }
        ])

    monkeypatch.setattr(news_client.ak, "stock_news_em", fake_stock_news_em)

    result = fetch_stock_news("002782.SZ", limit=1)

    assert captured["symbol"] == "002782"
    assert result[0]["ts_code"] == "002782.SZ"
    assert result[0]["title"] == "测试新闻"


def test_filter_news_before_removes_future_news():
    items = [
        {"title": "before", "published_at": "2026-05-15 08:20:00"},
        {"title": "equal", "published_at": "2026-05-15 08:30:00"},
        {"title": "after", "published_at": "2026-05-15 09:31:00"},
    ]

    result = filter_news_before(items, "2026-05-15 08:30:00")

    assert [item["title"] for item in result] == ["before", "equal"]
