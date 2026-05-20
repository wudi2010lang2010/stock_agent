import json
from datetime import datetime
from pathlib import Path

from hot_stock_agent.reports.theme_filter import is_excluded_theme


def build_empty_overnight_context(trade_date: str, prev_trade_date: str) -> dict:
    return {
        "trade_date": trade_date,
        "prev_trade_date": prev_trade_date,
        "generated_at": datetime.now().strftime("%Y-%m-%dT%H:%M:%S"),
        "market_review": {
            "market_regime": "未知",
            "limit_up_count": 0,
            "limit_down_count": 0,
            "max_ladder": 0,
            "blow_rate": None,
            "promotion_rate": None,
            "strong_themes": [],
            "retreat_themes": [],
            "summary": "复盘数据不可用，使用空上下文降级运行。",
        },
        "news_items": [],
        "themes": [],
        "context_candidates": [],
        "data_quality": {
            "review_available": False,
            "news_available": False,
            "theme_mapping_available": False,
            "auction_available": False,
        },
        "warnings": ["盘前上下文数据不足，预测主要依赖原有行情和榜单指标。"],
    }


def summarize_market_review(limit_df, concept_detail) -> dict:
    if limit_df is None or limit_df.empty:
        return build_empty_overnight_context("", "")["market_review"]

    if "limit" in limit_df.columns:
        limit_up = limit_df[limit_df["limit"] == "U"]
        limit_down = limit_df[limit_df["limit"] == "D"]
    else:
        limit_up = limit_df
        limit_down = limit_df.iloc[0:0]

    max_ladder = int(limit_df["limit_times"].max()) if "limit_times" in limit_df.columns and not limit_df.empty else 0

    strong_themes = []
    if concept_detail is not None and not concept_detail.empty and "concept_name" in concept_detail.columns:
        up_codes = set(limit_up["ts_code"].dropna().astype(str).tolist())
        concept_up = concept_detail[concept_detail["ts_code"].isin(up_codes)]
        counts = concept_up["concept_name"].value_counts().head(20)
        strong_themes = [
            {
                "theme_name": name,
                "limit_up_count": int(count),
                "reason": f"昨日涨停股中有 {int(count)} 只属于该题材。",
            }
            for name, count in counts.items()
            if not is_excluded_theme(name)
        ][:10]

    limit_up_count = int(len(limit_up))
    if limit_up_count >= 80 and max_ladder >= 4:
        regime = "进攻"
    elif limit_up_count >= 50:
        regime = "均衡"
    else:
        regime = "防守"

    return {
        "market_regime": regime,
        "limit_up_count": limit_up_count,
        "limit_down_count": int(len(limit_down)),
        "max_ladder": max_ladder,
        "blow_rate": None,
        "promotion_rate": None,
        "strong_themes": strong_themes,
        "retreat_themes": [],
        "summary": f"昨日涨停 {limit_up_count} 只，跌停 {int(len(limit_down))} 只，连板高度 {max_ladder}。",
    }


def enrich_overnight_context_from_collectors(context: dict, collector_results: dict) -> dict:
    popularity = collector_results.get("popularity", {}) if collector_results else {}
    concept = collector_results.get("concept", {}) if collector_results else {}
    concept_detail = concept.get("concept_detail")

    # V3.17: use iwencai (same source + same date as market_context)
    limit_df = None
    try:
        from hot_stock_agent.utils.iwencai_client import get_limit_up_candidates
        query_date = context.get("prev_trade_date", "") or context.get("trade_date", "")
        if query_date:
            limit_df = get_limit_up_candidates(query_date)
            if limit_df is not None and not limit_df.empty:
                print(f"[overnight] iwencai limit_up for {query_date}: {len(limit_df)} stocks")
    except Exception as e:
        print(f"[overnight] iwencai limit_up failed: {e}")

    # Fallback: popularity collector's limit_list (akshare lhb_detail)
    if limit_df is None or limit_df.empty:
        limit_df = popularity.get("limit_list")

    review = summarize_market_review(limit_df, concept_detail)
    context["market_review"] = review
    context.setdefault("data_quality", {})["review_available"] = bool(limit_df is not None and not limit_df.empty)

    themes = []
    for item in review.get("strong_themes", [])[:8]:
        theme_name = item.get("theme_name", "")
        related_stocks = []
        if concept_detail is not None and not concept_detail.empty and theme_name:
            matched = concept_detail[concept_detail["concept_name"] == theme_name]
            related_stocks = matched["ts_code"].dropna().astype(str).drop_duplicates().head(30).tolist()
        count = int(item.get("limit_up_count", 0) or 0)
        themes.append({
            "theme_name": theme_name,
            "source": "昨日复盘",
            "direction": "利好",
            "strength": min(1.0, count / 5),
            "freshness": 0.7,
            "continuation": min(1.0, count / 4),
            "crowding_risk": 0.75 if count >= 5 else 0.35,
            "related_stocks": related_stocks,
            "reason": item.get("reason", ""),
        })

    context["themes"] = themes
    context.setdefault("data_quality", {})["theme_mapping_available"] = bool(themes)
    if themes:
        context["warnings"] = [
            warning for warning in context.get("warnings", [])
            if "上下文数据不足" not in warning
        ]
    return context


def fetch_overnight_news(context: dict, max_items: int = 12) -> list[dict]:
    from hot_stock_agent.utils import iwencai_client

    trade_date = context.get("trade_date", "")
    queries = [f"{trade_date} A股 盘前 早报 行业 利好"]
    for theme in context.get("themes", [])[:5]:
        name = theme.get("theme_name", "")
        if name:
            queries.append(f"{trade_date} {name} 最新消息 利好")

    seen_titles = set()
    news_items = []
    for query in queries:
        for item in iwencai_client.search_news(query, size=3):
            title = item.get("title", "")
            if not title or title in seen_titles:
                continue
            seen_titles.add(title)
            news_items.append(item)
            if len(news_items) >= max_items:
                return news_items
    return news_items


def apply_news_to_context(context: dict, news_items: list[dict]) -> dict:
    context["news_items"] = news_items or []
    context.setdefault("data_quality", {})["news_available"] = bool(news_items)
    if not news_items:
        warnings = context.setdefault("warnings", [])
        warning = "部分原新闻源不可用，但替代新闻源已尝试启用。"
        if warning not in warnings:
            warnings.append(warning)
        return context

    themes = context.setdefault("themes", [])
    for theme in themes:
        theme_name = theme.get("theme_name", "")
        matched = []
        if not theme_name:
            continue
        for item in news_items:
            text = f"{item.get('title', '')} {item.get('summary', '')}"
            if theme_name in text:
                matched.append({
                    "title": item.get("title", ""),
                    "source": item.get("source", ""),
                    "publish_time": item.get("publish_time", ""),
                    "url": item.get("url", ""),
                })
        if matched:
            theme["news_items"] = matched[:3]
            theme["source"] = f"{theme.get('source', '昨日复盘')}+隔夜新闻"
            theme["strength"] = min(1.0, float(theme.get("strength", 0) or 0) + 0.15)
            theme["freshness"] = min(1.0, max(float(theme.get("freshness", 0) or 0), 0.9))
            theme["reason"] = f"{theme.get('reason', '')} 隔夜新闻继续提及该题材。".strip()
    return context


def apply_layer3_news_to_context(context: dict, stock_codes: list[str] = None, cutoff_time: str = None) -> dict:
    from hot_stock_agent.utils.news_client import fetch_layer3_news

    news_result = fetch_layer3_news(stock_codes or [], global_limit=30, stock_limit=3, cutoff_time=cutoff_time)
    news_items = news_result.get("all_news", [])
    context["news_items"] = news_items
    context.setdefault("data_quality", {})["news_available"] = bool(news_items)
    context.setdefault("data_quality", {})["news_sources"] = news_result.get("data_quality", {})

    if not news_items:
        warnings = context.setdefault("warnings", [])
        warning = "部分原新闻源缺失，但替代新闻源/个股新闻风险已启用。"
        if warning not in warnings:
            warnings.append(warning)
        return context

    _map_news_to_existing_themes(context, news_items)
    context["stock_news_risks"] = _extract_stock_news_risks(news_items)
    return context


def _map_news_to_existing_themes(context: dict, news_items: list[dict]):
    for theme in context.get("themes", []):
        theme_name = theme.get("theme_name", "")
        if not theme_name:
            continue
        matched = []
        for item in news_items:
            if item.get("source_type") == "stock_news":
                continue
            text = f"{item.get('title', '')} {item.get('summary', '')}"
            if theme_name in text:
                matched.append({
                    "title": item.get("title", ""),
                    "source": item.get("source", ""),
                    "published_at": item.get("published_at", ""),
                    "url": item.get("url", ""),
                })
        if matched:
            theme["news_items"] = matched[:3]
            theme["source"] = f"{theme.get('source', '昨日复盘')}+新闻"
            theme["strength"] = min(1.0, float(theme.get("strength", 0) or 0) + 0.15)
            theme["freshness"] = min(1.0, max(float(theme.get("freshness", 0) or 0), 0.9))
            theme["reason"] = f"{theme.get('reason', '')} 新闻继续提及该题材。".strip()


def _extract_stock_news_risks(news_items: list[dict]) -> dict:
    risk_words = {
        "异常波动": "交易异常波动",
        "未披露重大事项": "无重大事项支撑",
        "不涉及应披露": "无重大事项支撑",
        "净利润减少": "业绩下滑",
        "净利润下降": "业绩下滑",
        "同比下降": "业绩下滑",
        "减持": "减持风险",
        "监管": "监管风险",
        "问询": "问询风险",
    }
    risks = {}
    for item in news_items:
        if item.get("source_type") != "stock_news":
            continue
        code = item.get("ts_code", "")
        if not code:
            continue
        text = f"{item.get('title', '')} {item.get('summary', '')}"
        for word, label in risk_words.items():
            if word in text:
                risks.setdefault(code, [])
                risk_item = {
                    "risk": label,
                    "title": item.get("title", ""),
                    "published_at": item.get("published_at", ""),
                    "source": item.get("source", ""),
                    "url": item.get("url", ""),
                }
                if risk_item not in risks[code]:
                    risks[code].append(risk_item)
    return risks


def write_overnight_context_files(context: dict, output_dir: Path):
    output_dir.mkdir(parents=True, exist_ok=True)
    json_path = output_dir / "overnight_context.json"
    md_path = output_dir / "overnight_context.md"

    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(context, f, ensure_ascii=False, indent=2)

    lines = [
        "# 盘前上下文",
        "",
        f"**预测日期**: {context.get('trade_date', '')}",
        f"**复盘基准日**: {context.get('prev_trade_date', '')}",
        "",
        "## 昨日复盘",
        context.get("market_review", {}).get("summary", "复盘数据不可用。"),
        "",
        "## 今日题材催化",
    ]
    themes = context.get("themes", [])
    if themes:
        for item in themes:
            lines.append(f"- {item.get('theme_name', '')}: {item.get('reason', '')}")
    else:
        lines.append("- 暂无可用题材催化。")

    tide = context.get("capital_tide", {})
    if tide:
        lines.extend([
            "",
            "## 资金潮汐",
            f"- 阶段：{tide.get('phase', '未知')}",
            f"- 策略倾向：{tide.get('strategy_bias', '')}",
            f"- 判断依据：{tide.get('reason', '')}",
        ])

    news_items = context.get("news_items", [])
    if news_items:
        lines.extend(["", "## 隔夜新闻"])
        for item in news_items[:10]:
            source = item.get("source", "")
            title = item.get("title", "")
            published_at = item.get("published_at", "")
            lines.append(f"- [{source}] {published_at} {title}")

    stock_risks = context.get("stock_news_risks", {})
    if stock_risks:
        lines.extend(["", "## 个股新闻风险"])
        for code, risks in stock_risks.items():
            for risk in risks[:3]:
                lines.append(f"- {code} {risk.get('risk', '')}: {risk.get('title', '')}")

    warnings = context.get("warnings", [])
    if warnings:
        lines.extend(["", "## 数据风险"])
        for warning in warnings:
            lines.append(f"- {warning}")

    with open(md_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
