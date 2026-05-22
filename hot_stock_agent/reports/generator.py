"""报告生成：JSON 输出 + Markdown + Rich 终端 Panel"""
import json
from pathlib import Path
from datetime import datetime
from typing import List
from rich.console import Console
from rich.panel import Panel
from rich.table import Table
from ..utils.formatters import NpEncoder

from ..config import settings
from ..context.short_emotion import build_short_emotion_snapshot
from ..models.state import MarketContext
from .executability import (
    adapt_prediction_for_report,
    build_run_phase,
    personal_filter_text,
    should_downgrade_top3,
    resolve_report_mode,
)
from .funnel_checks import build_funnel_checks
from .sector_matcher import classify_sector_membership, get_excluded_theme_tags

console = Console()


def build_report_output_dir(reference_date: str, output_suffix: str = None, reports_dir: Path = None) -> Path:
    """Build report output directory, optionally appending a safe comparison suffix."""
    base = reports_dir or settings.REPORTS_DIR
    if not output_suffix:
        return base / reference_date
    safe_suffix = "".join(ch if ch.isalnum() or ch in ("_", "-") else "_" for ch in output_suffix)
    return base / f"{reference_date}_{safe_suffix}"


def resolve_report_input_path(report_dir: Path) -> Path:
    """Return V3 report input path, falling back to legacy Claude filename."""
    v3_path = report_dir / settings.REPORT_INPUT_FILE
    if v3_path.exists():
        return v3_path
    legacy_path = report_dir / settings.LEGACY_REPORT_INPUT_FILE
    return legacy_path


def resolve_report_dir_for_date(
    reference_date: str,
    reports_dir: Path = None,
    output_suffix: str = None,
    require_input: bool = False,
) -> Path:
    """Resolve the best report directory for a date, including suffixed runs.

    Exact date directories keep priority. If the exact directory is absent or
    lacks report input when required, fall back to the latest suffixed directory
    such as ``YYYYMMDD_pre`` or ``YYYYMMDD_v319_verify``.
    """
    base = reports_dir or settings.REPORTS_DIR
    if output_suffix:
        return build_report_output_dir(reference_date, output_suffix, reports_dir=base)

    exact = base / reference_date
    if exact.exists() and (not require_input or resolve_report_input_path(exact).exists()):
        return exact

    candidates = [
        item
        for item in base.glob(f"{reference_date}_*")
        if item.is_dir() and (not require_input or resolve_report_input_path(item).exists())
    ]
    if not candidates:
        return exact
    return sorted(candidates, key=_report_dir_mtime, reverse=True)[0]


def resolve_report_input_for_date(
    reference_date: str,
    reports_dir: Path = None,
    output_suffix: str = None,
) -> Path:
    report_dir = resolve_report_dir_for_date(
        reference_date,
        reports_dir=reports_dir,
        output_suffix=output_suffix,
        require_input=True,
    )
    return resolve_report_input_path(report_dir)


def resolve_previous_report_dir(
    reference_date: str,
    n: int = 1,
    reports_dir: Path = None,
    require_input: bool = False,
) -> Path:
    from hot_stock_agent.utils.date_utils import get_prev_trade_date

    prev_date = get_prev_trade_date(reference_date, n)
    return resolve_report_dir_for_date(prev_date, reports_dir=reports_dir, require_input=require_input)


def _report_dir_mtime(report_dir: Path) -> float:
    try:
        return report_dir.stat().st_mtime
    except OSError:
        return 0.0


def generate_outputs(
    predictions: list,
    market_context: MarketContext,
    reference_date: str,
    mode: str,
    cycle: str,
    defense_mode: bool,
    weights_used: dict,
    watch_list: list = None,
    output_dir: Path = None,
    generated_dt: datetime = None,
    collector_results: dict = None,
    stage_timings: dict = None,
    candidate_result: dict = None,
    global_data_quality: dict = None,
    overnight_context: dict = None,
):
    """生成 top20_full.json + top20_report_input.json + prediction.md"""
    if output_dir is None:
        output_dir = settings.REPORTS_DIR / reference_date
    output_dir.mkdir(parents=True, exist_ok=True)

    generated_dt = generated_dt or datetime.now()
    generated_at = generated_dt.strftime("%Y-%m-%dT%H:%M:%S")
    run_phase = build_run_phase(mode, generated_dt)

    # ── 执行层辅助数据：必须在 header 之前构建 ──
    market_for_funnel = _market_context_to_funnel_dict(market_context)
    emotion_for_funnel = build_short_emotion_snapshot(
        {"cycle": cycle, "defense_mode": defense_mode},
        market_context,
    )
    global_dq = global_data_quality if global_data_quality is not None else _compute_global_dq(collector_results)
    # Downgrade if market_context itself is low quality
    mc_quality = getattr(market_context, "market_context_quality", "high")
    if global_dq.get("status") == "high" and mc_quality == "low":
        global_dq = {**global_dq, "status": "degraded",
                     "affects": global_dq.get("affects", []) + ["market_context 质量不足（涨跌家数/成交额缺失）"]}
    if mc_quality == "low":
        global_dq = {**global_dq, "fallback_coverage": "partial"}

    # 情绪双口径对比
    overnight_review = (overnight_context or {}).get("market_review", {})
    emotion_basis_compare = _build_emotion_basis_compare(
        overnight_review, emotion_for_funnel, getattr(market_context, "data_basis_date", ""),
    )

    resolved_mode = resolve_report_mode(mode, run_phase)
    header = {
        "generated_at": generated_at,
        "mode": resolved_mode,
        "reference_date": reference_date,
        "run_phase": run_phase["run_phase"],
        "is_late_premarket": run_phase["is_late_premarket"],
        "is_post_market": run_phase.get("is_post_market", False),
        "late_warning": run_phase["late_warning"],
        "market_context": market_context.model_dump() if hasattr(market_context, "model_dump") else market_context,
        "short_emotion": emotion_for_funnel,
        "emotion_basis_compare": emotion_basis_compare,
        "global_data_quality": global_dq,
        "execution_strategy_allowed": _execution_allowed(
            global_dq, emotion_for_funnel,
            is_post_market=run_phase.get("is_post_market", False),
            market_context_quality=getattr(market_context, "market_context_quality", ""),
            market_permission=getattr(market_context, "market_permission", ""),
        ),
        "cycle": emotion_for_funnel.get("cycle", cycle),
        "defense_mode": defense_mode,
        "weights_used": weights_used,
        "theme_radar": {},
        "turnover_leader_context": {},
        "rotation_radar": {},
    }

    # ── 执行层适配：只影响报告表达和复盘视图，不改变原始排名/评分 ──
    base_report_predictions = []
    for p in predictions[:settings.OUTPUT_TOP_N]:
        funnel_checks = build_funnel_checks(p, market_for_funnel, emotion_for_funnel)
        base_report_predictions.append(
            adapt_prediction_for_report(
                p,
                market_context,
                funnel_checks,
                report_downgraded=False,
            )
        )

    top_sector = getattr(market_context, "top_sector_name", "")
    report_downgraded = should_downgrade_top3(market_context, base_report_predictions[:3])
    report_predictions = []
    for p in base_report_predictions:
        adapted = adapt_prediction_for_report(
            p,
            market_context,
            p.get("funnel_checks", {}),
            report_downgraded=report_downgraded,
        )
        rp = _to_report_prediction(adapted, top_sector)
        if global_dq.get("status") == "low":
            rp["trading_strategy"] = {**rp.get("trading_strategy", {}), "report_suppressed_by_quality": True}
        report_predictions.append(rp)

    # ── V3.19: theme radar + turnover context + rotation radar ──
    from hot_stock_agent.analysis.theme_radar import attach_theme_membership, build_theme_radar
    from hot_stock_agent.analysis.turnover_leaders import build_turnover_leader_context
    from hot_stock_agent.analysis.rotation_radar import build_rotation_radar

    turnover_leader_context = build_turnover_leader_context(
        trade_date=reference_date,
        basis_date=getattr(market_context, "data_basis_date", ""),
        leaders=_extract_turnover_leaders(collector_results or {}),
        mode=mode,
    )
    theme_radar = build_theme_radar(
        report_predictions,
        top_sector_name=getattr(market_context, "top_sector_name", ""),
        turnover_context=turnover_leader_context,
        mode=mode,
    )
    report_predictions = attach_theme_membership(report_predictions, theme_radar)
    rotation_radar = build_rotation_radar(
        theme_radar,
        turnover_leader_context,
        market_permission=getattr(market_context, "market_permission", ""),
        mode=mode,
    )
    # Update header with V3.19 analysis results
    header["theme_radar"] = theme_radar
    header["turnover_leader_context"] = turnover_leader_context
    header["rotation_radar"] = rotation_radar

    execution_by_key = {
        (item.get("rank"), item.get("ts_code")): {
            "personal_filter": item.get("personal_filter", {}),
            "trading_strategy_for_report": item.get("trading_strategy", {}),
            "execution_downgrade_reasons": item.get("execution_downgrade_reasons", []),
        }
        for item in report_predictions
    }
    theme_by_key = {
        (item.get("rank"), item.get("ts_code")): item.get("theme_membership", {})
        for item in report_predictions
    }

    # ── top20_full.json（含原始指标）──
    full_predictions = []
    for p in predictions[:settings.OUTPUT_TOP_N]:
        entry = dict(p)
        if "raw" in entry:
            entry["dimension_scores_raw"] = entry.pop("raw")
        entry["execution_view"] = execution_by_key.get(
            (entry.get("rank"), entry.get("ts_code")),
            {"personal_filter": {}, "trading_strategy_for_report": {}, "execution_downgrade_reasons": []},
        )
        theme_membership = theme_by_key.get((entry.get("rank"), entry.get("ts_code")), {})
        entry["theme_execution_view"] = {
            "theme_membership": theme_membership,
            "rotation_relevance": {},
            "theme_warnings": [],
        }
        full_predictions.append(entry)

    full_data = {**header, "predictions": full_predictions, "artifact_role": "debug_full_dump"}
    if watch_list:
        full_data["watch_list"] = watch_list

    full_path = output_dir / "top20_full.json"
    with open(full_path, "w", encoding="utf-8") as f:
        json.dump(full_data, f, ensure_ascii=False, indent=2, cls=NpEncoder)
    console.print(f"[green]top20_full.json → {full_path}[/green]")

    # ── top20_report_input.json（报告输入：仅维度分 + 标签，不传原始指标）──
    report_input_data = {**header, "predictions": report_predictions, "artifact_role": "report_input"}
    if watch_list:
        report_input_data["watch_list"] = watch_list

    report_input_path = output_dir / settings.REPORT_INPUT_FILE
    with open(report_input_path, "w", encoding="utf-8") as f:
        json.dump(report_input_data, f, ensure_ascii=False, indent=2, cls=NpEncoder)
    console.print(f"[green]{settings.REPORT_INPUT_FILE} → {report_input_path}[/green]")

    if settings.WRITE_LEGACY_REPORT_INPUT:
        legacy_path = output_dir / settings.LEGACY_REPORT_INPUT_FILE
        legacy_data = {**report_input_data, "artifact_role": "model_compression_input"}
        with open(legacy_path, "w", encoding="utf-8") as f:
            json.dump(legacy_data, f, ensure_ascii=False, indent=2, cls=NpEncoder)
        console.print(f"[yellow]{settings.LEGACY_REPORT_INPUT_FILE} → {legacy_path}[/yellow]")

    # ── prediction.md ──
    md_path = output_dir / "prediction.md"
    resolved_mode_for_md = resolve_report_mode(mode, run_phase)
    _write_markdown_report(
        report_predictions,
        market_context,
        reference_date,
        resolved_mode_for_md,
        cycle,
        defense_mode,
        md_path,
        run_phase=run_phase,
        report_downgraded=report_downgraded,
        generated_dt=generated_dt,
        emotion=emotion_for_funnel,
        global_data_quality=header.get("global_data_quality", {}),
        emotion_basis_compare=emotion_basis_compare,
        execution_strategy_allowed=header.get("execution_strategy_allowed", True),
        theme_radar=theme_radar,
        turnover_leader_context=turnover_leader_context,
        rotation_radar=rotation_radar,
    )
    console.print(f"[green]prediction.md → {md_path}[/green]")

    return full_data, report_input_data


def print_risk_panels(predictions: list):
    """终端输出高风险 + Alpha 特例的 Rich Panel"""
    import re
    def _strip_emoji(text):
        return re.sub(r'[^\w\u4e00-\u9fff\s,./;:\[\]()（）\-\+=]', '?', str(text))

    for p in predictions:
        if p.get("risk_level") == "高" or p.get("conflict_alerts"):
            flags = ", ".join(p.get("risk_flags", []))
            conflicts = _strip_emoji(", ".join(p.get("conflict_alerts", [])))
            body = f"风险标签: [{flags}]\n维度冲突: {conflicts}" if conflicts else f"风险标签: [{flags}]"
            print(f"[RISK] {p.get('ts_code')} {p.get('name')} | 风险标签: [{flags}] | 维度冲突: {conflicts}")

        if p.get("is_alpha"):
            print(f"[ALPHA] {p.get('ts_code')} {p.get('name')} | type={p.get('alpha_type')}")


def _to_report_prediction(adapted: dict, top_sector_name: str = "") -> dict:
    concept_tags = adapted.get("concept_tags", [])
    return {
        "rank": adapted.get("rank"),
        "ts_code": adapted.get("ts_code"),
        "name": adapted.get("name"),
        "total_score": adapted.get("total_score"),
        "dimensions": adapted.get("dimensions"),
        "risk_level": adapted.get("risk_level"),
        "risk_flags": adapted.get("risk_flags"),
        "reason_short": adapted.get("reason_short"),
        "conflict_alerts": adapted.get("conflict_alerts", []),
        "game_state": adapted.get("game_state", ""),
        "is_alpha": adapted.get("is_alpha", False),
        "alpha_type": adapted.get("alpha_type", ""),
        "sector_name": adapted.get("sector_name", ""),
        "concept_tags": concept_tags,
        "excluded_theme_tags": get_excluded_theme_tags(concept_tags),
        "sector_membership": classify_sector_membership(adapted, top_sector_name),
        "tag": adapted.get("tag", ""),
        "data_quality": adapted.get("data_quality", {}),
        "trading_strategy": adapted.get("trading_strategy", {}),
        "trading_strategy_original": adapted.get("trading_strategy_original", {}),
        "watch_strategy": adapted.get("watch_strategy", ""),
        "capital_tide": adapted.get("capital_tide", {}),
        "funnel_checks": adapted.get("funnel_checks", {}),
        "personal_filter": adapted.get("personal_filter", {}),
        "execution_downgrade_reasons": adapted.get("execution_downgrade_reasons", []),
    }


def _write_markdown_report(
    predictions,
    market_context,
    reference_date,
    mode,
    cycle,
    defense_mode,
    path,
    run_phase=None,
    report_downgraded=False,
    generated_dt=None,
    emotion=None,
    global_data_quality=None,
    emotion_basis_compare=None,
    execution_strategy_allowed=True,
    theme_radar=None,
    turnover_leader_context=None,
    rotation_radar=None,
):
    output_n = settings.DEFENSE_TOP_N if defense_mode else settings.FINAL_TOP_N
    top_candidates = predictions[:min(3, output_n)]
    backup_candidates = predictions[3:output_n]
    tide = {}
    for p in predictions:
        if p.get("capital_tide"):
            tide = p.get("capital_tide")
            break
    emotion = emotion or build_short_emotion_snapshot(
        {"cycle": cycle, "defense_mode": defense_mode},
        market_context,
    )
    global_dq = global_data_quality or {}
    gdq_status = str(global_dq.get("status", "unknown"))
    gdq_missing = global_dq.get("missing_components", [])
    market_for_funnel = _market_context_to_funnel_dict(market_context)
    emotion_missing = "无" if not emotion["missing_fields"] else ", ".join(emotion["missing_fields"])
    run_phase = run_phase or build_run_phase(mode, generated_dt)
    generated_dt = generated_dt or datetime.now()
    if run_phase.get("is_post_market"):
        title = "# A股热门股票盘后回放观察报告"
    elif run_phase.get("is_auction"):
        title = "# A股热门股票竞价阶段观察报告"
    elif run_phase.get("is_late_premarket"):
        title = "# A股热门股票盘中补跑观察报告"
    else:
        title = "# A股热门股票盘前交易辅助报告"
    top3_all_unrelated = _top3_all_unrelated(top_candidates)
    top3_title = "## Top3 优先观察候选" if report_downgraded else "## Top3 核心候选"
    if top3_all_unrelated:
        top3_title = "## Top3 高分观察候选（非主线确认）"

    # Build data quality line from global_data_quality
    core_missing = global_dq.get("core_missing", [])
    non_core_missing = global_dq.get("non_core_missing", [])
    quality_line = f"- 数据质量：{gdq_status}"
    if core_missing:
        quality_line += f"；核心缺失：{', '.join(str(m) for m in core_missing[:8])}"
    if non_core_missing:
        quality_line += f"；非核心缺失：{', '.join(str(m) for m in non_core_missing[:8])}"
    if not core_missing and not non_core_missing and (not gdq_status or gdq_status in ("high", "unknown")):
        quality_line += "；缺失说明：无"

    lines = [
        title,
        f"**预测时间**: {generated_dt.strftime('%Y-%m-%d %H:%M')} | **报告日期**: {reference_date} | **模式**: {mode}",
        "",
        "> 本报告只做分析、提醒和风控辅助，不自动下单，不构成确定性买卖指令。",
        "",
    ]
    if run_phase.get("late_warning"):
        lines.extend([f"> {run_phase['late_warning']}", ""])

    lines.extend([
        "## 大盘",
        "",
        f"- 数据基准：{getattr(market_context, 'data_basis_date', reference_date)} {getattr(market_context, 'data_basis_label', '')}".rstrip(),
        quality_line,
        f"- 市场许可：{getattr(market_context, 'market_permission', '数据不足')}；{getattr(market_context, 'market_permission_reason', '')}",
        f"- 市场情绪：{_value_or_pending(getattr(market_context, 'sentiment', ''))}",
        f"- 涨跌比：{_value_or_pending(getattr(market_context, 'up_down_ratio', None))}",
        f"- 上涨家数：{_value_or_pending(getattr(market_context, 'up_count', None))}，下跌家数：{_value_or_pending(getattr(market_context, 'down_count', None))}",
        f"- 北向资金：{_format_north_flow(market_context)}",
        f"- 大盘结论：{_market_permission_text(market_context, defense_mode)}",
        "",
        "## 短线情绪周期",
        "",
    ])
    # Dual-source emotion display
    ebc = emotion_basis_compare or {}
    if emotion.get("source"):
        lines.append(f"- 口径：{emotion['source']}（{emotion.get('basis_date', '')}）")
    lines.extend([
        f"- 当前周期：{emotion.get('cycle', cycle) or '待完善'}",
        f"- 防守模式：{'是' if defense_mode else '否'}",
        f"- 置信度：{emotion['confidence']}",
        f"- 涨停/跌停：{_value_or_pending(emotion['limit_up_count'])} / {_value_or_pending(emotion['limit_down_count'])}",
        f"- 炸板率：{_value_or_pending(emotion['blow_up_rate'])}",
        f"- 高位反馈：{emotion['high_position_feedback']}",
        f"- 亏钱效应：{emotion['money_loss_effect']}",
        f"- 题材持续性：{emotion['theme_persistence']}",
        f"- 缺失字段：{emotion_missing}",
        "- 数据说明：缺失字段只降低置信度，不用本地历史文件伪装实时情绪。",
        f"- 连板高度：{_value_or_pending(emotion.get('max_ladder', getattr(market_context, 'max_ladder', None)))}",
        f"- 情绪说明：{_cycle_text(emotion.get('cycle', cycle) or cycle, defense_mode)}",
    ])
    # 情绪口径对比
    if ebc and ebc.get("overnight"):
        lines.extend(["", "### 情绪口径说明", ""])
        o = ebc["overnight"]
        m = ebc["market_context"]
        lines.append(
            f"- 复盘口径（overnight_review，{o.get('source', '')}{o.get('basis_date', '')}）："
            f"涨停{o.get('limit_up_count', 0)}，连板高度{o.get('max_ladder', 0)}，"
            f"regime={o.get('regime', '未知')}"
        )
        lines.append(
            f"- 市场上下文口径（market_context，{m.get('source', '')}{m.get('basis_date', '')}）："
            f"涨停{m.get('limit_up_count', 0)}，连板高度{m.get('max_ladder', 0)}"
        )
        if ebc.get("is_inconsistent"):
            lines.append("- ⚠️ 两个口径不一致，以上数据不可混写成一个结论。请分别参考复盘口径和市场上下文口径。")

    # V3.19: theme radar sections
    if theme_radar:
        lines.extend(_render_theme_radar_markdown(theme_radar))
    if turnover_leader_context:
        lines.extend(_render_turnover_leader_markdown(turnover_leader_context))
    if rotation_radar:
        lines.extend(_render_rotation_radar_markdown(rotation_radar))

    lines.extend([
        "",
        "## 市场热度标签 / 主线候选",
        "",
        f"- 市场热度标签：{_sector_text(market_context)}",
        "- 板块持续性：待完善；现阶段只使用已有 market_context 字段，不伪造连续上榜或批量涨停数据。",
        "",
        "## 候选池漏斗",
        "",
        "| 层级 | 判断项 | 当前结论 |",
        "| --- | --- | --- |",
        f"| 第一层 | 大盘允许 | {_market_permission_text(market_context, defense_mode)} |",
        f"| 第二层 | 短线情绪支持 | {_cycle_text(emotion.get('cycle', cycle), defense_mode)} |",
        f"| 第三层 | 主线板块确认 | {_sector_text(market_context)} |",
        "| 第四层 | 活跃股过滤 | 已由候选池分层和成交活跃度完成初筛。 |",
        "| 第五层 | 技术启动确认 | 使用技术维度评分；缺少形态明细时按数据缺失降低置信度。 |",
        "| 第六层 | 资金确认 | 使用资金维度评分与资金潮汐；缺少明细时不补造结论。 |",
        "| 第七层 | 风控过滤 | 使用风险等级、风险标签和维度冲突过滤，单票纪律线按 -5% 管理。 |",
        f"| 第八层 | Top3/Top10 输出 | {'Top3 为优先观察候选' if report_downgraded else 'Top3 为核心候选'}，Top4-10 为备选观察，不等于买入清单。 |",
        "",
        top3_title,
        "",
    ])
    if report_downgraded:
        lines.append("> 当前市场许可不足，Top3 只代表观察优先级，不代表开仓顺序。")
        lines.append("")
        if top3_all_unrelated:
            lines.append("- 定位：非主线候选，排名来自综合评分不代表主线龙头；只有盘中确认后才考虑。")
        else:
            linked = sum(1 for p in top_candidates if (p.get("theme_membership") or {}).get("is_in_candidate_theme"))
            if linked >= 1:
                lines.append(f"- 定位：{linked}/{len(top_candidates)} 只命中主线候选方向，观察优先但不代表开仓顺序。")
            else:
                lines.append("- 定位：优先观察候选，不代表开仓顺序；只有盘中确认后才考虑。")
    else:
        if top3_all_unrelated:
            lines.append("- 定位：非主线候选，不等于无条件买入；盘中仍需验证大盘、板块和个股承接。")
        else:
            lines.append("- 定位：核心候选，不等于无条件买入；盘中仍需验证大盘、板块和个股承接。")
    lines.append(_render_premarket_candidate_table(top_candidates))
    lines.extend([
        "",
        "## Top4-10 备选观察",
        "",
        "- 定位：备选观察，不作为买入清单；只有盘中走出更强确定性才提升优先级。",
        _render_premarket_candidate_table(backup_candidates),
        "",
        "## 操作/风控",
        "",
        "- 买入纪律：至少等待盘中量价、换手、板块强度共同验证，不因排名单独追高。",
        "- T+1 提醒：当日买入无法当日卖出，必须把隔夜风险纳入仓位判断。",
        "- 止损纪律：单票亏损不得超过 -5%；-3% 预警，-4% 强风险提示，触及 -5% 优先纪律处理。",
        "- 仓位纪律：Top3 也只代表优先观察，不代表满仓或无条件买入。",
    ])
    if tide:
        lines.extend([
            "",
            "### 资金潮汐判断",
            "",
            f"- 阶段：{tide.get('phase', '未知')}",
            f"- 策略倾向：{tide.get('strategy_bias', '')}",
            f"- 判断依据：{tide.get('reason', '')}",
        ])

    # Top3 strategy section — suppressed when execution not allowed
    if gdq_status == "low" or not execution_strategy_allowed:
        lines.extend(["", "### Top3 数据不足，仅作观察", ""])
        if gdq_status == "low":
            lines.append("> 全局数据质量为低，核心数据源缺失，以下仅保留观察排序和降级原因，不输出执行策略。")
        else:
            lines.append("> 短线情绪关键字段缺失或 limit_stats 不可用，以下仅保留观察排序和降级原因，不输出执行策略。")
        lines.append("")
        for p in top_candidates:
            member = p.get("sector_membership", {})
            reasons = p.get("execution_downgrade_reasons", [])
            lines.append(f"### {p.get('rank')}、{p.get('name', '')}（{p.get('ts_code', '')}）")
            lines.append(f"- 板块归属：{member.get('label', '未知')}（{member.get('reason', '')}）")
            lines.append(f"- 降级原因：{'；'.join(reasons) if reasons else '数据质量不足，仅作观察'}")
            lines.append("")
    else:
        if top3_all_unrelated:
            lines.extend(["", "### Top3 非主线观察清单", ""])
        else:
            lines.extend(["", "### Top3 条件化观察策略" if report_downgraded else "### Top3 条件化交易策略", ""])
        for p in top_candidates:
            strategy = p.get("trading_strategy", {})
            funnel = p.get("funnel_checks") or build_funnel_checks(p, market_for_funnel, emotion)
            personal = p.get("personal_filter", {})
            reasons = p.get("execution_downgrade_reasons", [])
            member = p.get("sector_membership", {})
            lines.append(f"### {p.get('rank')}、{p.get('name', '')}（{p.get('ts_code', '')}）")
            tm = p.get("theme_membership", {})
            lines.append(f"- 板块归属：{_theme_membership_label(tm, member)}")
            lines.append(f"- 漏斗检查：{funnel['summary']}")
            lines.append(f"- 可交易性：{personal_filter_text(personal)}")
            lines.append(f"- 最大可买：{personal.get('max_affordable_lots', 0)} 手，约 {personal.get('estimated_position_amount', 0)} 元")
            lines.append(f"- 降级原因：{'；'.join(reasons) if reasons else '无'}")
            if report_downgraded:
                lines.append(f"- 观察条件：{'；'.join(strategy.get('entry_conditions', [])) or '等待盘中量价、板块和承接同步确认。'}")
                lines.append(f"- 放弃观察条件：{'；'.join(strategy.get('invalid_conditions', [])) or '大盘、板块或个股承接不确认。'}")
                lines.append(f"- 风险提醒：{strategy.get('buy_timing', '等待盘中确认，不追高')}；T+1 下不把观察优先级当作开仓顺序。")
            else:
                lines.append(f"- 买入时机：{strategy.get('buy_timing', '缺少盘中确认，策略可信度下降。')}")
                lines.append(f"- 仓位建议：{strategy.get('position_suggestion', '谨慎观察。')}")
                lines.append(f"- 触发条件：{'；'.join(strategy.get('entry_conditions', []))}")
                lines.append(f"- 止盈策略：{'；'.join(strategy.get('take_profit_strategy', []))}")
                lines.append(f"- 止损策略：{'；'.join(strategy.get('stop_loss_strategy', []))}")
                lines.append(f"- 失效条件：{'；'.join(strategy.get('invalid_conditions', []))}")
            lines.append("")
    if report_downgraded:
        lines = [line.replace("核心候选", "优先观察候选") for line in lines]
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))


def _render_premarket_candidate_table(items):
    if not items:
        return "暂无。\n"
    lines = [
        "| # | 代码 | 名称 | 总分 | 热度 | 资金 | 技术 | 题材 | 机构 | 核心理由 | 风险 |",
        "|---|------|------|------|------|------|------|------|------|---------|------|",
    ]
    for p in items:
        dims = p.get("dimensions", {})
        lines.append(
            f"| {p['rank']} | {p['ts_code']} | {p.get('name', '')} | {p.get('total_score', 0):.1f} | "
            f"{dims.get('popularity', 0):.0f} | {dims.get('capital_flow', 0):.0f} | "
            f"{dims.get('technical', 0):.0f} | {dims.get('concept', 0):.0f} | "
            f"{dims.get('institutional', 0):.0f} | {p.get('reason_short', '')} | "
            f"{p.get('risk_level', '')} |"
        )
    return "\n".join(lines) + "\n"


def _value_or_pending(value):
    if value is None:
        return "缺失"
    if value == "":
        return "待完善"
    return value


def _market_context_to_funnel_dict(market_context):
    return {
        "sentiment": getattr(market_context, "sentiment", ""),
        "top_sector_name": getattr(market_context, "top_sector_name", ""),
        "market_permission": getattr(market_context, "market_permission", ""),
    }


def _format_north_flow(market_context):
    detail = getattr(market_context, "north_flow_detail", "")
    total = getattr(market_context, "north_flow_total", None)
    if detail:
        return detail
    if total is None:
        return "待完善"
    return f"{total:+.2f}亿"


def _market_permission_text(market_context, defense_mode):
    permission = getattr(market_context, "market_permission", "")
    reason = getattr(market_context, "market_permission_reason", "")
    if permission and permission != "数据不足":
        return f"{permission}；{reason}".strip("；")
    if permission == "数据不足":
        return f"{permission}；{reason}".strip("；")
    if defense_mode:
        return "防守模式开启，大盘不支持激进开仓。"
    sentiment = str(getattr(market_context, "sentiment", "") or "")
    ratio = getattr(market_context, "up_down_ratio", 0) or 0
    if "弱" in sentiment or ratio < 0.8:
        return "大盘偏弱，只允许低仓观察。"
    if "强" in sentiment or ratio >= 1.2:
        return "大盘允许，但仍需盘中确认承接。"
    return "大盘中性，降低追高，等待确认。"


def _cycle_text(cycle, defense_mode):
    if not cycle:
        return "待完善"
    if cycle == "高位分歧":
        return "涨停和连板仍强，但亏钱效应明显，优先防守和风险控制。"
    if cycle in ("高潮后谨慎"):
        return "连板数据强劲但情绪过热，注意转向风险，优先防守。"
    if defense_mode or cycle in ("退潮", "冰点"):
        return f"{cycle}阶段，优先防守和风险控制。"
    if cycle in ("启动", "主升", "修复"):
        return f"{cycle}阶段，短线情绪支持观察核心候选。"
    if cycle in ("高潮", "分歧"):
        return f"{cycle}阶段，注意高位分歧和次日兑现风险。"
    return f"{cycle}阶段，情绪指标待盘中继续确认。"


def _execution_allowed(global_dq: dict, emotion: dict, is_post_market: bool = False,
                       market_context_quality: str = "", market_permission: str = "") -> bool:
    if is_post_market:
        return False
    if global_dq.get("status") == "low":
        return False
    if market_context_quality == "low":
        return False
    if market_permission == "数据不足":
        return False
    if emotion.get("emotion_supported") in ("不判定",):
        return False
    return True


def _top3_all_unrelated(top_candidates: list) -> bool:
    if not top_candidates:
        return False
    for p in top_candidates:
        sm = p.get("sector_membership", {})
        if sm.get("status") in ("main_sector", None, ""):
            return False
    return True


def _sector_text(market_context):
    name = getattr(market_context, "top_sector_name", "")
    pct = getattr(market_context, "top_sector_pct", None)
    if not name:
        return "待完善；当前缺少可靠主线板块字段。"
    if pct is None:
        return f"{name}；涨幅数据缺失，降低置信度。"
    pct_val = float(pct) if pct else 0
    if abs(pct_val) < 1.0:
        return f"未确认（{name} +{pct_val:.2f}% 未达阈値，不视为强主线）"
    return f"{name}（{pct:+.2f}%）"


def _warnings_text(market_context):
    warnings = getattr(market_context, "market_context_warnings", []) or []
    if not warnings:
        return "无"
    return "，".join(str(item) for item in warnings if item)


def _extract_turnover_leaders(collector_results: dict) -> list | None:
    """Extract top-10 by turnover from daily_basic snapshot or popularity data, sorted by amount desc."""
    all_rows = []
    # Priority: technical.daily_basic (tencent, has amount) > popularity limit_list/ths_hot
    for key in ("technical", "daily_basic", "popularity"):
        raw = collector_results.get(key, {})
        if not isinstance(raw, dict):
            continue
        src = raw
        if key == "technical":
            src = raw.get("daily_basic")
            if src is None:
                continue
        # src can be DataFrame or dict
        dfs = [src] if hasattr(src, 'columns') else []
        if isinstance(src, dict):
            for sub_key in ("daily_basic", "ths_hot", "dc_hot", "limit_list"):
                candidate = src.get(sub_key) if isinstance(src, dict) else None
                if candidate is not None and hasattr(candidate, 'columns'):
                    dfs.append(candidate)
        for df in dfs:
            if not hasattr(df, 'empty') or df.empty:
                continue
            if "ts_code" not in df.columns:
                continue
            for _, r in df.iterrows():
                d = r.to_dict()
                amt = float(d.get("amount") or 0)
                pct = float(d.get("pct_chg") or d.get("pct_change") or 0)
                if amt > 0:
                    all_rows.append({
                        "ts_code": str(d.get("ts_code", "")),
                        "name": str(d.get("name", "")),
                        "amount": amt,
                        "pct_chg": pct,
                        "theme_tags": d.get("ths_reason_tags", []) if isinstance(d.get("ths_reason_tags"), list) else [],
                    })
            if all_rows:
                break
        if all_rows:
            break
    if not all_rows:
        return None

    all_rows.sort(key=lambda x: x["amount"], reverse=True)
    leaders = all_rows[:10]
    for i, row in enumerate(leaders):
        row["rank"] = i + 1
    has_amount = any(r["amount"] > 0 for r in leaders)
    if not has_amount:
        leaders[0].setdefault("_amount_missing", True)
    return leaders


def _theme_membership_label(tm: dict, sm: dict) -> str:
    """Build the per-stock label using theme_membership first, sector_membership fallback."""
    matched = tm.get("matched_themes", [])
    if matched:
        return f"主线候选方向（命中{'、'.join(matched[:3])}）"
    if tm.get("is_in_candidate_theme"):
        return f"主线候选方向"
    return f"{sm.get('label', '未知')}（{sm.get('reason', '')}）"


def _render_theme_radar_markdown(theme_radar: dict) -> list:
    lines = ["", "## 主线候选簇", ""]
    status = theme_radar.get("theme_status", "主线未确认")
    lines.append(f"- 主线状态：{status}")
    invalid = theme_radar.get("invalid_theme_labels", [])
    if invalid:
        labels = "、".join(item.get("label", "") for item in invalid[:8])
        lines.append(f"- 不可作为主线的标签：{labels}")
        lines.append("- 说明：上述标签属于交易属性、持股背景或宽泛指数标签，不作为交易主线。")
    candidates = theme_radar.get("theme_candidates", [])
    if not candidates:
        lines.append("- 候选方向：暂无有效产业题材共振，主线未确认。")
        return lines
    lines.extend(["", "| 方向 | 状态 | 分数 | 证据 | 盘中确认条件 |", "|---|---|---:|---|---|"])
    for item in candidates[:3]:
        evidence = "；".join(item.get("evidence", [])[:2]) or "证据不足"
        lines.append(
            f"| {item.get('theme_name', '')} | {item.get('status', '')} | "
            f"{item.get('score', 0)} | {evidence} | 10:30 看成交额、涨停扩散和 Top10 承接 |"
        )
    return lines


def _render_turnover_leader_markdown(ctx: dict) -> list:
    lines = ["", "## 昨日成交额核心股承接", ""]
    lines.append(f"- 数据状态：{ctx.get('data_status', 'missing')}")
    lines.append(f"- 基准日：{ctx.get('basis_date', '')}")
    lines.append(f"- Top1-5：{ctx.get('top1_5_summary', {}).get('status', '数据不足')}")
    lines.append(f"- Top6-10：{ctx.get('top6_10_summary', {}).get('status', '数据不足')}")
    lines.append(f"- 结论：{ctx.get('conclusion', '数据不足')}")
    if ctx.get("data_mode") == "pre_market_pending":
        lines.append("- 说明：盘前只记录昨日成交额核心，今日承接需开盘后确认。")
    return lines


def _render_rotation_radar_markdown(rotation: dict) -> list:
    lines = ["", "## 主线切换雷达", ""]
    lines.append(f"- 切换状态：{rotation.get('rotation_status', '暂无明确切换迹象')}")
    warnings = rotation.get("warnings", [])
    for item in warnings[:3]:
        lines.append(f"- 提醒：{item}")
    candidates = rotation.get("rotation_candidates", [])
    if candidates:
        lines.extend(["", "| 类型 | 方向 | 置信度 | 确认条件 | 失效条件 |", "|---|---|---|---|---|"])
        for item in candidates[:3]:
            observe = "；".join(item.get("observe_conditions", [])[:2])
            fail = "；".join(item.get("fail_conditions", [])[:2])
            lines.append(
                f"| {item.get('type', '')} | {item.get('to_theme', '')} | "
                f"{item.get('confidence', '')} | {observe} | {fail} |"
            )
    forbidden = rotation.get("forbidden_actions", [])
    if forbidden:
        lines.append(f"- 禁止动作：{'；'.join(forbidden[:3])}")
    return lines


def _concept_coverage_from_results(collector_results: dict | None) -> float:
    if not collector_results:
        return 1.0
    concept = collector_results.get("concept", {})
    if not isinstance(concept, dict):
        return 1.0
    cd = concept.get("concept_detail")
    if cd is not None and hasattr(cd, '__len__'):
        return min(1.0, len(cd) / 50.0)  # refine pool is 50
    return 1.0


def _popularity_coverage_from_results(collector_results: dict | None) -> float:
    if not collector_results:
        return 1.0
    pop = collector_results.get("popularity", {})
    if not isinstance(pop, dict):
        return 1.0
    ths = pop.get("ths_hot")
    dc = pop.get("dc_hot")
    if ths is not None and hasattr(ths, '__len__') and len(ths) > 0:
        return min(1.0, len(ths) / 20.0)
    if dc is not None and hasattr(dc, '__len__') and len(dc) > 0:
        return min(1.0, len(dc) / 20.0)
    return 1.0


def _build_emotion_basis_compare(
    overnight_review: dict,
    market_emotion: dict,
    default_basis_date: str = "",
) -> dict:
    overnight = {
        "basis_date": overnight_review.get("prev_trade_date", default_basis_date) or default_basis_date,
        "source": "昨日复盘",
        "limit_up_count": overnight_review.get("limit_up_count", 0),
        "limit_down_count": overnight_review.get("limit_down_count", 0),
        "max_ladder": overnight_review.get("max_ladder", 0),
        "regime": overnight_review.get("market_regime", "未知"),
    }
    market = {
        "basis_date": market_emotion.get("basis_date", default_basis_date),
        "source": market_emotion.get("source", "市场上下文"),
        "limit_up_count": market_emotion.get("limit_up_count", 0),
        "limit_down_count": market_emotion.get("limit_down_count", 0),
        "max_ladder": market_emotion.get("max_ladder", 0),
    }
    ov_lu = overnight.get("limit_up_count", 0) or 0
    mc_lu = market.get("limit_up_count", 0) or 0
    lu_diff = abs(ov_lu - mc_lu) / max(max(ov_lu, mc_lu), 1)
    ladder_diff = abs((overnight.get("max_ladder", 0) or 0) - (market.get("max_ladder", 0) or 0))
    is_inconsistent = lu_diff > 0.20 or ladder_diff >= 3
    return {
        "overnight": overnight,
        "market_context": market,
        "is_inconsistent": is_inconsistent,
    }


def _compute_global_dq(collector_results: dict | None) -> dict:
    if not collector_results:
        return {"status": "unknown", "missing_components": [], "core_missing": [], "non_core_missing": [], "affects": []}
    meta = collector_results.get("_meta", {})
    collectors = meta.get("collectors", {}) if isinstance(meta, dict) else {}

    missing_all = []
    for name, info in collectors.items():
        if not isinstance(info, dict):
            continue
        status = str(info.get("status", ""))
        if status == "missing":
            missing_all.append(f"{name}_collector")
        datasets = info.get("datasets", {}) if isinstance(info.get("datasets", {}), dict) else {}
        for ds_name, ds_info in datasets.items():
            if isinstance(ds_info, dict) and ds_info.get("status") == "missing":
                missing_all.append(ds_name)

    # Effective quality via capability-based judgment
    from hot_stock_agent.adapters.effective_quality import compute_effective_quality
    fallback_available = [a for a in ("ths_market", "ths_sector", "ths_astock", "ths_report")]
    pop_cov = _popularity_coverage_from_results(collector_results)
    concept_cov = _concept_coverage_from_results(collector_results)
    eq = compute_effective_quality(missing_all, collector_results, fallback_available,
                                   popularity_coverage_ratio=pop_cov, concept_available_ratio=concept_cov)

    return {
        "status": eq["status"],
        "missing_components": eq["raw_missing_components"],
        "core_missing": eq["core_missing_after_fallback"],
        "non_core_missing": eq["non_core_missing_after_fallback"],
        "fallback_attempted": eq["fallback_attempted"],
        "fallback_available": eq["fallback_available"],
        "fallback_coverage": eq["fallback_coverage"],
        "affects": eq["affects"],
    }


def _build_dq_affects(missing: list[str]) -> list[str]:
    affects = []
    for item in missing:
        if any(k in item for k in ("dc_hot", "hsgt_top10", "ths_hot")):
            affects.append("热度维度降级")
        elif any(k in item for k in ("moneyflow_dc",)):
            affects.append("资金维度缺榜")
        elif any(k in item for k in ("concept_detail", "dc_concept")):
            affects.append("题材维度降级")
    if not affects:
        affects.append("非核心数据缺失")
    return list(dict.fromkeys(affects))
