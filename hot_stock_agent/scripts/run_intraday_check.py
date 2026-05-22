"""盘中轻量快照入口 — 每 30 分钟运行，仅用 rt_k"""
import sys
from pathlib import Path
PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

import argparse
import json
from datetime import datetime
from hot_stock_agent.config import settings
from hot_stock_agent.context.short_emotion import build_short_emotion_snapshot
from hot_stock_agent.reports.funnel_checks import build_funnel_checks
from hot_stock_agent.reports.intraday_chain import build_intraday_chain_summary
from hot_stock_agent.reports.intraday_timepoints import get_timepoint_label, previous_standard_time
from hot_stock_agent.trading.discipline import evaluate_position
from hot_stock_agent.trading.ledger import load_ledger
from hot_stock_agent.utils import tushare_client as tc
from rich.console import Console
from rich.table import Table

console = Console()


def _safe_float(value, default=0.0):
    try:
        if value is None:
            return default
        return float(value)
    except (TypeError, ValueError):
        return default


def format_amount(value):
    amount = _safe_float(value)
    if amount <= 0:
        return "-"
    if amount >= 100000000:
        return f"{amount / 100000000:.2f}亿"
    return f"{amount / 10000:.0f}万"


def format_trade_date(date_text):
    if len(date_text) == 8:
        return f"{date_text[:4]}-{date_text[4:6]}-{date_text[6:]}"
    return date_text


def format_trade_time(time_text):
    if len(time_text) == 4:
        return f"{time_text[:2]}:{time_text[2:]}"
    return time_text


def assess_market(indices, stocks):
    sh_pct = _safe_float(indices.get("000001.SH", {}).get("pct_chg"))
    cy_pct = _safe_float(indices.get("399006.SZ", {}).get("pct_chg"))
    strong_count = sum(1 for s in stocks if _safe_float(s.get("pct_chg")) >= 3)
    risk_count = sum(1 for s in stocks if _safe_float(s.get("pct_chg")) <= -3)

    if sh_pct <= -1 or cy_pct <= -1 or risk_count > strong_count:
        return {
            "label": "偏弱防守",
            "summary": "指数或候选池表现偏弱，盘中容错率下降。",
            "suggestion": "降低追高冲动，优先观察强势股能否放量承接；弱势股以风险控制为先。",
        }
    if sh_pct >= 0.5 and cy_pct >= 0.5 and strong_count >= risk_count:
        return {
            "label": "偏强进攻",
            "summary": "指数和候选池同步偏强，短线情绪较活跃。",
            "suggestion": "可以关注放量走强且未明显过热的标的，但仍需等待回踩或承接确认。",
        }
    return {
        "label": "震荡观察",
        "summary": "指数分化或候选池强弱并存，方向尚未完全确认。",
        "suggestion": "适合轻仓观察，等待量能和价格方向进一步确认。",
    }


def assess_stock(stock, position_trades=None, current_date=None):
    pct = _safe_float(stock.get("pct_chg"))
    amount = _safe_float(stock.get("amount"))
    turnover = _safe_float(stock.get("turnover_rate"))
    volume_ratio = _safe_float(stock.get("volume_ratio"))
    missing = [k for k in ("amount", "turnover_rate", "volume_ratio") if _safe_float(stock.get(k)) <= 0]

    if pct <= -3 and volume_ratio >= 1.5:
        bucket = "risk"
        status = "放量回撤"
        suggestion = "风险加大，优先观察是否跌破盘中支撑，不宜急着接下跌惯性。"
        invalid_if = "若随后快速收回跌幅且量能温和，弱势判断需要重新评估。"
    elif pct <= -3:
        bucket = "risk"
        status = "弱势回撤"
        suggestion = "价格表现偏弱，先看风险，不把反抽当成趋势确认。"
        invalid_if = "若重新站回分时均线并放量转强，可从风险组移回观察组。"
    elif pct >= 5 and (turnover >= 8 or volume_ratio >= 2):
        bucket = "strong"
        status = "放量走强"
        suggestion = "强势但已有过热迹象，不宜追高，等待回踩承接或二次确认。"
        invalid_if = "若冲高后放量回落，强势判断失效。"
    elif pct >= 3 and volume_ratio >= 1.5:
        bucket = "strong"
        status = "放量走强"
        suggestion = "主力承接较强，可继续观察量价是否同步保持。"
        invalid_if = "若涨幅回落且量比继续放大，可能转为派发风险。"
    elif abs(pct) <= 1 and volume_ratio <= 0.8:
        bucket = "watch"
        status = "缩量观望"
        suggestion = "方向不明确，等待放量突破或跌破后再判断。"
        invalid_if = "若突然放量突破早盘高点，观察级别上调。"
    else:
        bucket = "watch"
        status = "普通观察"
        suggestion = "继续跟踪价格和量能变化，暂不做激进判断。"
        invalid_if = "若出现放量上攻或放量回撤，需要重新分组。"

    confidence = "中"
    if missing:
        confidence = "低"
        suggestion += " 成交额/换手率/量比有缺失，结论置信度降低。"

    result = dict(stock)
    result.update({
        "bucket": bucket,
        "status": status,
        "suggestion": suggestion,
        "invalid_if": invalid_if,
        "confidence": confidence,
        "missing_fields": missing,
        "amount_text": format_amount(amount),
    })
    result.update(_build_position_context(stock, position_trades or [], current_date))
    return result


def load_open_positions(path):
    ledger = load_ledger(path)
    positions = {}
    for trade in ledger.get("trades", []):
        if trade.get("status") != "open":
            continue
        if int(trade.get("remaining_quantity", 0)) <= 0:
            continue
        positions.setdefault(trade.get("ts_code", ""), []).append(trade)
    return positions


def build_premarket_stock_map(report_data):
    return {
        stock.get("ts_code"): stock
        for stock in report_data.get("predictions", [])
        if stock.get("ts_code")
    }


def build_intraday_context_from_premarket(report_data):
    """提取盘中快照继承的报告级上下文，并对成交额承接/切换雷达做盘中重算。"""
    market_context = report_data.get("market_context", {}) or {}
    short_emotion = report_data.get("short_emotion", {}) or {}
    theme_radar = report_data.get("theme_radar", {}) or {}
    pre_turnover = report_data.get("turnover_leader_context", {}) or {}

    # V3.19: recompute turnover context with real-time quotes
    from hot_stock_agent.analysis.turnover_leaders import build_turnover_leader_context
    from hot_stock_agent.analysis.rotation_radar import build_rotation_radar
    leaders = pre_turnover.get("leaders", [])
    realtime_leaders = []
    if leaders:
        codes = [item["ts_code"] for item in leaders if item.get("ts_code")]
        try:
            from hot_stock_agent.utils.tencent_client import get_quotes
            rt = get_quotes(codes)
            miss_count = 0
            if rt is not None and not rt.empty:
                rt_map = rt.set_index("ts_code").to_dict(orient="index")
                for item in leaders:
                    code = item.get("ts_code", "")
                    realtime = rt_map.get(code, {})
                    if realtime and realtime.get("pct_chg") is not None:
                        new_item = {
                            "ts_code": code,
                            "name": item.get("name", ""),
                            "rank": item.get("rank", 0),
                            "amount": realtime.get("amount", item.get("amount", 0)),
                            "pct_chg": float(realtime.get("pct_chg") or realtime.get("pct_change") or 0),
                            "theme_tags": item.get("theme_tags", []),
                        }
                        realtime_leaders.append(new_item)
                    else:
                        miss_count += 1
            else:
                miss_count = len(leaders)
        except Exception as e:
            print(f"[intraday] real-time quotes failed for leaders: {e}")
            miss_count = len(leaders)
    intraday_turnover = build_turnover_leader_context(
        trade_date=pre_turnover.get("trade_date", ""),
        basis_date=pre_turnover.get("basis_date", ""),
        leaders=realtime_leaders if realtime_leaders else None,
        mode="intraday",
    )
    intraday_rotation = build_rotation_radar(
        theme_radar, intraday_turnover,
        market_permission=market_context.get("market_permission", ""),
        mode="intraday",
    )

    return {
        "market_context": market_context,
        "short_emotion": short_emotion,
        "theme_radar": theme_radar,
        "turnover_leader_context": intraday_turnover,
        "rotation_radar": intraday_rotation,
        "context_source": "盘前报告基准",
        "basis_date": (
            short_emotion.get("basis_date")
            or market_context.get("data_basis_date")
            or report_data.get("reference_date", "")
        ),
        "basis_label": (
            short_emotion.get("source")
            or market_context.get("data_basis_label")
            or "盘前报告基准"
        ),
    }


def merge_premarket_metadata(realtime_stock, premarket_stock=None):
    if not premarket_stock:
        return dict(realtime_stock)
    merged = {}
    for key in (
        "rank",
        "total_score",
        "dimensions",
        "sector_name",
        "concept_tags",
        "tag",
        "risk_level",
        "risk_flags",
        "reason_short",
        "capital_tide",
        "data_quality",
        "funnel_checks",
        "personal_filter",
        "execution_downgrade_reasons",
        "theme_membership",
        "theme_execution_view",
        "sector_membership",
        "trading_strategy",
        "watch_strategy",
    ):
        if key in premarket_stock:
            merged[key] = premarket_stock.get(key)
    merged.update(realtime_stock)
    return merged


def _build_position_context(stock, position_trades, current_date):
    if not position_trades:
        return {
            "position_state": "未持仓观察",
            "position_discipline": "未持仓，若新开仓需考虑 T+1 隔夜风险。",
        }

    current_price = _safe_float(stock.get("close"))
    lots_text = f"{len(position_trades)}笔" if len(position_trades) > 1 else "1笔"
    if current_price <= 0:
        return {
            "position_state": f"已持仓处理（{lots_text}）",
            "position_discipline": "实时现价缺失，暂停浮盈亏和 -5% 纪律线计算，降低置信度。",
        }
    evaluations = [
        evaluate_position(trade, current_price, current_date or "")
        for trade in position_trades
    ]
    worst = min(evaluations, key=lambda item: item["return_pct"])
    t1_text = "T+1 可卖" if worst["can_sell"] else "T+1 不可卖"
    distance = max(worst["return_pct"] - (-5.0), 0.0)
    discipline = (
        f"{t1_text}；浮动收益 {worst['return_pct']:+.2f}%；"
        f"距离 -5% 纪律线 {distance:.2f} 个百分点；{worst['action']}"
    )
    return {
        "position_state": f"已持仓处理（{lots_text}）",
        "position_discipline": discipline,
        "position_eval": worst,
    }


def _render_stock_table(stocks):
    if not stocks:
        return "暂无。\n"
    lines = [
        "| 排名 | 代码 | 名称 | 现价 | 涨跌幅 | 成交额 | 换手率 | 量比 | 状态 | 漏斗检查 | 持仓状态 | 辅助建议 | 持仓纪律 | 反向验证点 |",
        "| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | --- | --- | --- | --- | --- | --- |",
    ]
    for idx, stock in enumerate(stocks, 1):
        lines.append(
            "| {rank} | {code} | {name} | {close:.2f} | {pct:+.2f}% | {amount} | {turnover:.2f}% | {vr:.2f} | {status} | {funnel} | {position_state} | {suggestion} | {position_discipline} | {invalid_if} |".format(
                rank=idx,
                code=stock.get("ts_code", ""),
                name=stock.get("name", ""),
                close=_safe_float(stock.get("close")),
                pct=_safe_float(stock.get("pct_chg")),
                amount=stock.get("amount_text") or format_amount(stock.get("amount")),
                turnover=_safe_float(stock.get("turnover_rate")),
                vr=_safe_float(stock.get("volume_ratio")),
                status=stock.get("status", ""),
                funnel=stock.get("funnel_checks", {}).get("summary", "待完善"),
                position_state=stock.get("position_state", "未持仓观察"),
                suggestion=stock.get("suggestion", ""),
                position_discipline=stock.get("position_discipline", ""),
                invalid_if=stock.get("invalid_if", ""),
            )
        )
    return "\n".join(lines) + "\n"


def _format_missing_fields(fields):
    return "无" if not fields else ", ".join(str(item) for item in fields)


def _format_count(value):
    if value is None:
        return "缺失"
    return str(value)


def _format_pct_value(value):
    if value is None:
        return "缺失"
    try:
        return f"{float(value) * 100:.1f}%"
    except (TypeError, ValueError):
        return str(value)


def _normalize_intraday_context(premarket_context=None, premarket_market_context=None):
    if premarket_context:
        context = dict(premarket_context)
    else:
        context = {
            "market_context": premarket_market_context or {},
            "short_emotion": {},
            "theme_radar": {},
            "turnover_leader_context": {},
            "rotation_radar": {},
            "context_source": "盘前报告基准" if premarket_market_context else "",
        }
    context.setdefault("market_context", premarket_market_context or {})
    context.setdefault("short_emotion", {})
    context.setdefault("theme_radar", {})
    context.setdefault("turnover_leader_context", {})
    context.setdefault("rotation_radar", {})
    context.setdefault("context_source", "盘前报告基准")
    return context


def _resolve_intraday_emotion(context):
    emotion = context.get("short_emotion") or {}
    if emotion:
        return emotion
    market_context = context.get("market_context") or {}
    return build_short_emotion_snapshot({"cycle": "混沌", "defense_mode": False}, market_context)


def _render_context_basis_note(context):
    basis_date = context.get("basis_date") or context.get("market_context", {}).get("data_basis_date", "")
    basis_label = context.get("basis_label") or context.get("market_context", {}).get("data_basis_label", "盘前报告基准")
    basis_text = f"{basis_date} {basis_label}".strip()
    lines = [
        "## 字段口径说明",
        "",
        "- 盘中实时字段：指数、个股现价、涨跌幅、成交额、换手率、量比。",
        "- 盘前基准字段：市场环境、短线情绪、主线候选簇、昨日成交额核心承接、主线切换雷达。",
        f"- 基准来源：{basis_text or '盘前报告基准'}；这些字段不是盘中实时重算。",
        "- 若实时接口失败或字段缺失，本报告只降低相关判断置信度，不使用历史文件伪装实时结果。",
        "",
    ]
    return lines


def _render_short_emotion_section(emotion):
    missing = _format_missing_fields(emotion.get("missing_fields", []))
    return [
        "## 短线情绪周期",
        "",
        f"- 周期：{emotion.get('cycle', '待确认')}",
        f"- 置信度：{emotion.get('confidence', '低')}",
        f"- 涨停家数：{_format_count(emotion.get('limit_up_count'))}",
        f"- 跌停家数：{_format_count(emotion.get('limit_down_count'))}",
        f"- 连板高度：{_format_count(emotion.get('max_ladder'))}",
        f"- 上涨率：{_format_pct_value(emotion.get('advance_rate'))}",
        f"- 炸板率：{_format_pct_value(emotion.get('blow_up_rate'))}",
        f"- 高位反馈：{emotion.get('high_position_feedback', '待完善')}",
        f"- 亏钱效应：{emotion.get('money_loss_effect', '待完善')}",
        f"- 题材持续性：{emotion.get('theme_persistence', '待完善')}",
        f"- 缺失字段：{missing}",
        "- 说明：以上为盘前基准，不是盘中实时重算；盘中实时情绪字段不足时只降低置信度。",
        "",
    ]


def _stock_matches_theme(stock, theme_name, matched_codes):
    if stock.get("ts_code") in matched_codes:
        return True
    membership = stock.get("theme_membership", {}) or {}
    if theme_name in (membership.get("matched_themes") or []):
        return True
    labels = [stock.get("sector_name", "")]
    labels.extend(stock.get("concept_tags") or [])
    labels.extend(stock.get("ths_reason_tags") or [])
    return theme_name in labels


def _render_intraday_theme_followup(context, assessed):
    radar = context.get("theme_radar") or {}
    candidates = radar.get("theme_candidates") or []
    lines = [
        "## 盘前主线候选延续",
        "",
    ]
    if not candidates:
        lines.extend([
            f"- 盘前主线状态：{radar.get('theme_status', '主线未确认')}",
            "- 暂无可追踪的盘前主线候选，盘中只观察个股强弱，不把泛化标签当作主线。",
            "",
        ])
        return lines

    lines.append(f"- 盘前主线状态：{radar.get('theme_status', '待确认')}")
    for candidate in candidates[:3]:
        theme_name = candidate.get("theme_name", "候选主线")
        matched_codes = set(candidate.get("matched_stocks") or [])
        matched = [s for s in assessed if _stock_matches_theme(s, theme_name, matched_codes)]
        red_count = sum(1 for s in matched if _safe_float(s.get("pct_chg")) > 0)
        strong_count = sum(1 for s in matched if _safe_float(s.get("pct_chg")) >= 3)
        lines.append(
            f"- {theme_name}：盘前{candidate.get('status', '候选')}，置信度{candidate.get('confidence', '待确认')}；"
            f"盘中命中 {len(matched)} 只，红盘 {red_count} 只，强势 {strong_count} 只。"
        )
        if matched:
            detail = "；".join(
                f"{s.get('name', '')} {s.get('ts_code', '')} {_safe_float(s.get('pct_chg')):+.2f}%"
                for s in matched[:5]
            )
            lines.append(f"  - 命中个股：{detail}")
        for evidence in (candidate.get("evidence") or [])[:2]:
            lines.append(f"  - 盘前证据：{evidence}")
    lines.append("")
    return lines


def _render_intraday_rotation_followup(context):
    radar = context.get("rotation_radar") or {}
    lines = [
        "## 主线切换雷达",
        "",
        f"- 状态：{radar.get('rotation_status', '暂无明确切换迹象')}",
    ]
    candidates = radar.get("rotation_candidates") or []
    if candidates:
        for candidate in candidates[:3]:
            lines.append(
                f"- {candidate.get('type', '切换观察')}：{candidate.get('from_theme', '原方向')} → "
                f"{candidate.get('to_theme', '新方向')}，置信度{candidate.get('confidence', '待确认')}"
            )
    else:
        lines.append("- 切换候选：暂无。")
    for warning in (radar.get("warnings") or [])[:3]:
        lines.append(f"- 风险提示：{warning}")
    for action in (radar.get("forbidden_actions") or [])[:3]:
        lines.append(f"- 禁止动作：{action}")
    lines.append("")
    return lines


def build_intraday_markdown(
    date,
    time,
    indices,
    stocks,
    open_positions=None,
    chain_summary=None,
    premarket_market_context=None,
    premarket_context=None,
):
    label = get_timepoint_label(time)
    positions = open_positions or {}
    assessed = [
        assess_stock(s, positions.get(s.get("ts_code", ""), []), date)
        for s in stocks
    ]
    market = assess_market(indices, assessed)
    strong = [s for s in assessed if s["bucket"] == "strong"]
    risk = [s for s in assessed if s["bucket"] == "risk"]
    watch = [s for s in assessed if s["bucket"] == "watch"]
    missing_count = sum(1 for s in assessed if s.get("missing_fields"))
    held_count = sum(1 for s in assessed if str(s.get("position_state", "")).startswith("已持仓"))
    context = _normalize_intraday_context(premarket_context, premarket_market_context)
    emotion = _resolve_intraday_emotion(context)
    market_context = context.get("market_context") or {}
    market_for_funnel = {
        "sentiment": market["label"],
        "top_sector_name": market_context.get("top_sector_name", ""),
        "market_permission": market_context.get("market_permission", ""),
    }
    for stock in assessed:
        stock["funnel_checks"] = build_funnel_checks(stock, market_for_funnel, emotion)

    sh = indices.get("000001.SH", {})
    cy = indices.get("399006.SZ", {})
    lines = [
        f"# {format_trade_date(date)} {format_trade_time(time)} {label}盘中决策辅助报告",
        "",
        "> 本报告只做分析、提醒和风控辅助，不自动下单，不构成确定性买卖指令。",
        "",
    ]
    lines.extend(_render_context_basis_note(context))
    lines.extend([
        "## 大盘状态",
        "",
        f"- 上证指数：{_safe_float(sh.get('close')):.2f}（{_safe_float(sh.get('pct_chg')):+.2f}%）",
        f"- 创业板指：{_safe_float(cy.get('close')):.2f}（{_safe_float(cy.get('pct_chg')):+.2f}%）",
        f"- 环境判断：{market['label']}。{market['summary']}",
        f"- 总体建议：{market['suggestion']}",
        "",
    ])
    lines.extend(_render_short_emotion_section(emotion))
    lines.extend(_render_intraday_theme_followup(context, assessed))
    lines.extend(_render_intraday_rotation_followup(context))
    lines.extend([
        "## 盘中链路总结",
        "",
        f"- {chain_summary.get('premarket_top3_summary', '盘前 Top3 兑现：缺少盘前数据') if chain_summary else '盘前 Top3 兑现：缺少盘前数据'}",
        f"- {chain_summary.get('previous_time_summary', '上一时间点：无可对比快照') if chain_summary else '上一时间点：无可对比快照'}",
        "",
        "## 强势观察",
        "",
        _render_stock_table(strong),
        "## 风险回撤",
        "",
        _render_stock_table(risk),
        "## 普通观察",
        "",
        _render_stock_table(watch),
        "## 数据质量",
        "",
        f"- 实时行情股票数：{len(stocks)}",
        f"- 已匹配真实持仓股票数：{held_count}",
        f"- 强势观察：{len(strong)}，风险回撤：{len(risk)}，普通观察：{len(watch)}",
        f"- 成交额/换手率/量比存在缺失的股票数：{missing_count}",
        "- 若实时接口失败或字段缺失，本报告会降低相关判断置信度；不会用本地历史文件伪装实时结果。",
        "",
    ])
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description="盘中轻量快照")
    parser.add_argument("--time", type=str, required=True, help="时间点 HHMM (如 1000, 1030)")
    parser.add_argument("--date", type=str, default=datetime.now().strftime("%Y%m%d"),
                       help="日期 YYYYMMDD")
    args = parser.parse_args()

    from hot_stock_agent.reports.generator import resolve_report_dir_for_date, resolve_report_input_path
    report_dir = resolve_report_dir_for_date(args.date, reports_dir=settings.REPORTS_DIR, require_input=True)
    report_input = resolve_report_input_path(report_dir)
    if not report_input.exists():
        console.print(f"[yellow]未找到盘前预测: {report_input}[/yellow]")
        return

    with open(report_input, "r", encoding="utf-8") as f:
        data = json.load(f)

    top20_codes = [p["ts_code"] for p in data.get("predictions", [])[:20]]
    premarket_map = build_premarket_stock_map(data)
    intraday_context = build_intraday_context_from_premarket(data)

    # 实时行情：腾讯财经（零鉴权，盘中实时更新）
    from hot_stock_agent.utils.tencent_client import get_quotes
    tx_df = get_quotes(top20_codes + ["000001.SH", "399006.SZ"])
    tx_map = {}
    idx_snapshot = {}
    stock_snapshot = []
    if tx_df is not None and not tx_df.empty:
        for _, row in tx_df.iterrows():
            code = row["ts_code"]
            entry = {
                "ts_code": code,
                "name": row.get("name", ""),
                "close": float(row.get("close", 0)),
                "pct_chg": float(row.get("pct_chg", 0) if row.get("pct_chg") is not None else 0),
                "open": float(row.get("open", 0) if row.get("open") is not None else 0),
                "high": float(row.get("high", 0) if row.get("high") is not None else 0),
                "low": float(row.get("low", 0) if row.get("low") is not None else 0),
                "amount": float(row.get("amount", 0) if row.get("amount") is not None else 0),
                "turnover_rate": float(row.get("turnover_rate", 0) if row.get("turnover_rate") is not None else 0),
                "volume_ratio": float(row.get("volume_ratio", 0) if row.get("volume_ratio") is not None else 0),
            }
            if code in ("000001.SH", "399006.SZ"):
                idx_snapshot[code] = entry
            else:
                stock_snapshot.append(merge_premarket_metadata(entry, premarket_map.get(code)))
        stock_snapshot.sort(key=lambda x: top20_codes.index(x["ts_code"]) if x["ts_code"] in top20_codes else 999)

    console.print(f"\n[bold]盘中快照 {args.date} {args.time}[/bold]")
    sh = idx_snapshot.get("000001.SH", {})
    cy = idx_snapshot.get("399006.SZ", {})
    console.print(f"上证: {sh.get('close', 'N/A')} ({sh.get('pct_chg', 0):+.2f}%)")
    console.print(f"创业板: {cy.get('close', 'N/A')} ({cy.get('pct_chg', 0):+.2f}%)")

    table = Table(box=None, padding=(0, 1))
    table.add_column("代码")
    table.add_column("名称")
    table.add_column("现价")
    table.add_column("涨跌幅")
    for s in stock_snapshot:
        table.add_row(s["ts_code"], s.get("name", ""), f"{s['close']:.2f}", f"{s.get('pct_chg', 0):+.2f}%")
    console.print(table)

    current_snapshot = {
        "date": args.date,
        "time": args.time,
        "indices": idx_snapshot,
        "stocks": stock_snapshot,
        "intraday_context": intraday_context,
    }
    previous_snapshot = None
    previous_time = previous_standard_time(args.time)
    if previous_time:
        previous_path = report_dir / f"intraday_{previous_time}.json"
        if previous_path.exists():
            with open(previous_path, "r", encoding="utf-8") as f:
                previous_snapshot = json.load(f)
    chain_summary = build_intraday_chain_summary(data, current_snapshot, previous_snapshot)

    output_path = report_dir / f"intraday_{args.time}.json"
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump({**current_snapshot, "chain_summary": chain_summary}, f, ensure_ascii=False, indent=2)
    console.print(f"[green]快照 → {output_path}[/green]")
    markdown_path = report_dir / f"intraday_{args.time}.md"
    open_positions = load_open_positions(settings.LEDGER_FILE)
    markdown = build_intraday_markdown(
        args.date,
        args.time,
        idx_snapshot,
        stock_snapshot,
        open_positions,
        chain_summary,
        premarket_context=intraday_context,
    )
    with open(markdown_path, "w", encoding="utf-8") as f:
        f.write(markdown)
    console.print(f"[green]盘中报告 -> {markdown_path}[/green]")


if __name__ == "__main__":
    main()
