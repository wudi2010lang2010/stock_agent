"""News data helpers based on akshare sources."""
from datetime import datetime

import akshare as ak


def _safe_text(value) -> str:
    if value is None:
        return ""
    return str(value).strip()


def _to_yyyymmdd(value: str) -> str:
    text = _safe_text(value)
    if len(text) >= 10 and "-" in text:
        return text[:10].replace("-", "")
    return ""


def _normalize_datetime(value) -> str:
    text = _safe_text(value)
    if not text:
        return ""
    return text


def _parse_dt(value: str):
    text = _normalize_datetime(value)
    if not text:
        return None
    candidates = [text[:19], text[:16], text[:10]]
    for candidate, fmt in zip(candidates, ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d")):
        try:
            return datetime.strptime(candidate, fmt)
        except ValueError:
            continue
    return None


def filter_news_before(items: list[dict], cutoff_time: str = None) -> list[dict]:
    if not cutoff_time:
        return items
    cutoff = _parse_dt(cutoff_time)
    if cutoff is None:
        return items

    result = []
    for item in items:
        published = _parse_dt(item.get("published_at", ""))
        if published is None or published <= cutoff:
            result.append(item)
    return result


def fetch_cls_news(limit: int = 30) -> list[dict]:
    """Fetch 财联社电报快讯."""
    try:
        df = ak.stock_info_global_cls()
    except Exception as e:
        print(f"[news] cls failed: {str(e)[:80]}")
        return []
    if df is None or df.empty:
        return []

    items = []
    for _, row in df.head(limit).iterrows():
        title = _safe_text(row.get("标题"))
        if not title:
            continue
        publish_date = _safe_text(row.get("发布日期"))
        publish_time = _safe_text(row.get("发布时间"))
        published_at = f"{publish_date} {publish_time}".strip()
        items.append({
            "source_type": "cls_flash",
            "title": title,
            "summary": _safe_text(row.get("内容")),
            "source": "财联社",
            "published_at": published_at,
            "trade_date": _to_yyyymmdd(publish_date),
            "url": "",
        })
    return items


def fetch_eastmoney_global_news(limit: int = 50) -> list[dict]:
    """Fetch 东方财富全球财经资讯."""
    try:
        df = ak.stock_info_global_em()
    except Exception as e:
        print(f"[news] eastmoney global failed: {str(e)[:80]}")
        return []
    if df is None or df.empty:
        return []

    items = []
    for _, row in df.head(limit).iterrows():
        title = _safe_text(row.get("标题"))
        if not title:
            continue
        published_at = _normalize_datetime(row.get("发布时间"))
        items.append({
            "source_type": "eastmoney_global",
            "title": title,
            "summary": _safe_text(row.get("摘要")),
            "source": "东方财富",
            "published_at": published_at,
            "trade_date": _to_yyyymmdd(published_at),
            "url": _safe_text(row.get("链接")),
        })
    return items


def fetch_stock_news(ts_code: str, limit: int = 5) -> list[dict]:
    """Fetch 东方财富个股新闻. ts_code can be 002782.SZ or 002782."""
    symbol = _safe_text(ts_code).split(".")[0]
    if not symbol:
        return []
    try:
        df = ak.stock_news_em(symbol=symbol)
    except Exception as e:
        print(f"[news] stock {symbol} failed: {str(e)[:80]}")
        return []
    if df is None or df.empty:
        return []

    items = []
    for _, row in df.head(limit).iterrows():
        title = _safe_text(row.get("新闻标题"))
        if not title:
            continue
        published_at = _normalize_datetime(row.get("发布时间"))
        items.append({
            "source_type": "stock_news",
            "ts_code": ts_code,
            "title": title,
            "summary": _safe_text(row.get("新闻内容")),
            "source": _safe_text(row.get("文章来源")) or "东方财富",
            "published_at": published_at,
            "trade_date": _to_yyyymmdd(published_at),
            "url": _safe_text(row.get("新闻链接")),
        })
    return items


def dedupe_news(items: list[dict]) -> list[dict]:
    seen = set()
    result = []
    for item in items:
        key = (item.get("title", ""), item.get("published_at", ""))
        if not key[0] or key in seen:
            continue
        seen.add(key)
        result.append(item)
    return result


def fetch_layer3_news(
    stock_codes: list[str] = None,
    global_limit: int = 30,
    stock_limit: int = 3,
    cutoff_time: str = None,
) -> dict:
    started_at = datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
    cls_items = fetch_cls_news(limit=global_limit)
    em_items = fetch_eastmoney_global_news(limit=global_limit)
    stock_items = []
    for code in stock_codes or []:
        stock_items.extend(fetch_stock_news(code, limit=stock_limit))

    cls_items = filter_news_before(cls_items, cutoff_time)
    em_items = filter_news_before(em_items, cutoff_time)
    stock_items = filter_news_before(stock_items, cutoff_time)

    return {
        "generated_at": started_at,
        "cls_news": cls_items,
        "eastmoney_global_news": em_items,
        "stock_news": stock_items,
        "all_news": dedupe_news(cls_items + em_items + stock_items),
        "data_quality": {
            "cls_available": bool(cls_items),
            "eastmoney_global_available": bool(em_items),
            "stock_news_available": bool(stock_items),
        },
    }
