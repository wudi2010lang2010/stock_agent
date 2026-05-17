"""Intraday report chain summaries."""
from __future__ import annotations


def build_intraday_chain_summary(
    premarket: dict,
    current: dict,
    previous: dict | None = None,
) -> dict:
    current_map = {stock.get("ts_code"): stock for stock in current.get("stocks", [])}
    top3_parts = []
    for item in premarket.get("predictions", [])[:3]:
        stock = current_map.get(item.get("ts_code"))
        name = item.get("name", "")
        if stock:
            top3_parts.append(f"{name} {_safe_pct(stock.get('pct_chg')):+.2f}%")
        else:
            top3_parts.append(f"{name} 缺少实时数据")
    premarket_text = (
        "盘前 Top3 兑现：" + "；".join(top3_parts)
        if top3_parts
        else "盘前 Top3 兑现：缺少盘前数据"
    )

    previous_text = "上一时间点：无可对比快照"
    if previous:
        prev_rank = _rank_by_pct(previous.get("stocks", []))
        current_rank = _rank_by_pct(current.get("stocks", []))
        parts = []
        for stock in current.get("stocks", [])[:10]:
            code = stock.get("ts_code")
            if code in prev_rank and code in current_rank:
                direction = _rank_direction(prev_rank[code], current_rank[code])
                parts.append(f"{stock.get('name', '')} {direction}")
        previous_text = "上一时间点对比：" + "；".join(parts) if parts else "上一时间点：无共同股票"

    return {
        "premarket_top3_summary": premarket_text,
        "previous_time_summary": previous_text,
    }


def _rank_by_pct(stocks: list[dict]) -> dict[str, int]:
    ranked = sorted(stocks, key=lambda item: _safe_pct(item.get("pct_chg")), reverse=True)
    return {stock.get("ts_code"): idx for idx, stock in enumerate(ranked, 1)}


def _rank_direction(previous_rank: int, current_rank: int) -> str:
    if current_rank < previous_rank:
        return "上升"
    if current_rank > previous_rank:
        return "下降"
    return "持平"


def _safe_pct(value) -> float:
    try:
        if value is None:
            return 0.0
        return float(value)
    except (TypeError, ValueError):
        return 0.0
