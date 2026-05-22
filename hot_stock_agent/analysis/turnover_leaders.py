"""V3.19 turnover leaders — yesterday's top-volume stocks and their continuation."""
from __future__ import annotations


def build_turnover_leader_context(
    trade_date: str,
    basis_date: str = "",
    leaders: list | None = None,
    mode: str = "pre_market",
) -> dict:
    data_mode = "pre_market_pending" if mode == "pre_market" else "intraday_realtime"
    if not leaders:
        return {
            "trade_date": trade_date,
            "basis_date": basis_date,
            "data_status": "missing",
            "data_mode": data_mode,
            "leaders": [],
            "top1_5_summary": _empty_summary("数据不足"),
            "top6_10_summary": _empty_summary("数据不足"),
            "conclusion": "数据不足",
            "warnings": ["昨日成交额排行缺失，不参与主线确认"],
        }

    rows = []
    for idx, raw in enumerate(leaders[:10], start=1):
        row = dict(raw)
        row["rank"] = int(row.get("rank") or idx)
        row["status"] = "待开盘确认" if mode == "pre_market" else _leader_status(row.get("pct_chg"))
        rows.append(row)

    # Group by original rank, not list position
    rank1_5 = [r for r in rows if 1 <= r.get("rank", 0) <= 5]
    rank6_10 = [r for r in rows if 6 <= r.get("rank", 0) <= 10]
    top1_5 = _summarize(rank1_5, pending=(mode == "pre_market"),
                        degraded=(len(rank1_5) < 5 and mode == "intraday"))
    top6_10 = _summarize(rank6_10, pending=(mode == "pre_market"),
                         degraded=(len(rank6_10) < 5 and mode == "intraday"))
    conclusion = "待开盘确认" if mode == "pre_market" else _conclusion(top1_5["status"], top6_10["status"])
    missing_ranks = 10 - len(rows)
    warnings = []
    if missing_ranks > 0 and mode == "intraday":
        warnings.append(f"成交额核心股实时行情缺失 {missing_ranks} 只，结论降级")
        if top1_5["status"] == "部分缺失" or top6_10["status"] == "部分缺失":
            conclusion = "部分缺失，不判定方向"

    return {
        "trade_date": trade_date,
        "basis_date": basis_date,
        "data_status": "degraded" if (missing_ranks > 0 and mode == "intraday") else "available",
        "data_mode": data_mode,
        "leaders": rows,
        "top1_5_summary": top1_5,
        "top6_10_summary": top6_10,
        "conclusion": conclusion,
        "warnings": warnings,
        "missing_quote_count": missing_ranks,
    }


def _empty_summary(status: str) -> dict:
    return {"up_count": 0, "down_count": 0, "avg_pct_chg": None, "status": status}


def _leader_status(pct_chg) -> str:
    pct = float(pct_chg or 0)
    if pct >= 1.0:
        return "强承接"
    if pct <= -1.0:
        return "分歧走弱"
    return "震荡承接"


def _summarize(rows: list, pending: bool = False, degraded: bool = False) -> dict:
    if not rows:
        return _empty_summary("数据不足")
    if pending:
        return {"up_count": 0, "down_count": 0, "avg_pct_chg": None, "status": "待开盘确认"}
    if degraded:
        pct_values = [float(item.get("pct_chg") or 0) for item in rows]
        up_count = sum(1 for v in pct_values if v > 0)
        down_count = sum(1 for v in pct_values if v < 0)
        avg_pct = round(sum(pct_values) / len(pct_values), 2) if pct_values else 0
        return {"up_count": up_count, "down_count": down_count, "avg_pct_chg": avg_pct,
                "status": "部分缺失", "missing_count": 5 - len(rows)}
    pct_values = [float(item.get("pct_chg") or 0) for item in rows]
    up_count = sum(1 for value in pct_values if value > 0)
    down_count = sum(1 for value in pct_values if value < 0)
    avg_pct = round(sum(pct_values) / len(pct_values), 2)
    if up_count >= 3 and avg_pct > 0:
        status = "次核心承接"
    elif down_count >= 3 and avg_pct < 0:
        status = "核心分歧"
    else:
        status = "震荡分歧"
    return {"up_count": up_count, "down_count": down_count, "avg_pct_chg": avg_pct, "status": status}


def _conclusion(top1_5_status: str, top6_10_status: str) -> str:
    top1_strong = top1_5_status == "次核心承接"
    top6_strong = top6_10_status == "次核心承接"
    if top1_strong and top6_strong:
        return "核心延续"
    if not top1_strong and top6_strong:
        return "高低切倾向"
    if top1_strong and not top6_strong:
        return "核心抱团，扩散不足"
    return "资金承接失败"
