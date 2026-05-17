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
from ..models.state import MarketContext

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
):
    """生成 top20_full.json + top20_report_input.json + prediction.md"""
    if output_dir is None:
        output_dir = settings.REPORTS_DIR / reference_date
    output_dir.mkdir(parents=True, exist_ok=True)

    generated_at = datetime.now().strftime("%Y-%m-%dT%H:%M:%S")

    header = {
        "generated_at": generated_at,
        "mode": mode,
        "reference_date": reference_date,
        "market_context": market_context.model_dump() if hasattr(market_context, "model_dump") else market_context,
        "cycle": cycle,
        "defense_mode": defense_mode,
        "weights_used": weights_used,
    }

    # ── top20_full.json（含原始指标）──
    full_predictions = []
    for p in predictions[:settings.OUTPUT_TOP_N]:
        entry = dict(p)
        if "raw" in entry:
            entry["dimension_scores_raw"] = entry.pop("raw")
        full_predictions.append(entry)

    full_data = {**header, "predictions": full_predictions}
    if watch_list:
        full_data["watch_list"] = watch_list

    full_path = output_dir / "top20_full.json"
    with open(full_path, "w", encoding="utf-8") as f:
        json.dump(full_data, f, ensure_ascii=False, indent=2, cls=NpEncoder)
    console.print(f"[green]top20_full.json → {full_path}[/green]")

    # ── top20_report_input.json（报告输入：仅维度分 + 标签，不传原始指标）──
    report_predictions = []
    for p in predictions[:settings.OUTPUT_TOP_N]:
        report_predictions.append({
            "rank": p.get("rank"),
            "ts_code": p.get("ts_code"),
            "name": p.get("name"),
            "total_score": p.get("total_score"),
            "dimensions": p.get("dimensions"),
            "risk_level": p.get("risk_level"),
            "risk_flags": p.get("risk_flags"),
            "reason_short": p.get("reason_short"),
            "conflict_alerts": p.get("conflict_alerts", []),
            "game_state": p.get("game_state", ""),
            "is_alpha": p.get("is_alpha", False),
            "alpha_type": p.get("alpha_type", ""),
            "sector_name": p.get("sector_name", ""),
            "tag": p.get("tag", ""),
            "data_quality": p.get("data_quality", {}),
            "trading_strategy": p.get("trading_strategy", {}),
            "watch_strategy": p.get("watch_strategy", ""),
            "capital_tide": p.get("capital_tide", {}),
        })

    report_input_data = {**header, "predictions": report_predictions}
    if watch_list:
        report_input_data["watch_list"] = watch_list

    report_input_path = output_dir / settings.REPORT_INPUT_FILE
    with open(report_input_path, "w", encoding="utf-8") as f:
        json.dump(report_input_data, f, ensure_ascii=False, indent=2, cls=NpEncoder)
    console.print(f"[green]{settings.REPORT_INPUT_FILE} → {report_input_path}[/green]")

    if settings.WRITE_LEGACY_REPORT_INPUT:
        legacy_path = output_dir / settings.LEGACY_REPORT_INPUT_FILE
        with open(legacy_path, "w", encoding="utf-8") as f:
            json.dump(report_input_data, f, ensure_ascii=False, indent=2, cls=NpEncoder)
        console.print(f"[yellow]{settings.LEGACY_REPORT_INPUT_FILE} → {legacy_path}[/yellow]")

    # ── prediction.md ──
    md_path = output_dir / "prediction.md"
    _write_markdown_report(predictions, market_context, reference_date, mode, cycle, defense_mode, md_path)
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


def _write_markdown_report(predictions, market_context, reference_date, mode, cycle, defense_mode, path):
    lines = [
        f"# A股热门股票 Top 10 预测",
        f"**预测时间**: {datetime.now().strftime('%Y-%m-%d %H:%M')} | **数据基准**: {reference_date} | **模式**: {mode}",
        "",
        f"**周期**: {cycle} | **防守模式**: {'是' if defense_mode else '否'}",
        f"**市场情绪**: {getattr(market_context, 'sentiment', 'N/A')} | **涨跌比**: {getattr(market_context, 'up_down_ratio', 'N/A')}",
        "",
        "| # | 代码 | 名称 | 总分 | 热度 | 资金 | 技术 | 题材 | 机构 | 核心理由 | 风险 |",
        "|---|------|------|------|------|------|------|------|------|---------|------|",
    ]
    output_n = settings.DEFENSE_TOP_N if defense_mode else settings.FINAL_TOP_N
    for p in predictions[:output_n]:
        dims = p.get("dimensions", {})
        lines.append(
            f"| {p['rank']} | {p['ts_code']} | {p.get('name', '')} | {p.get('total_score', 0):.1f} | "
            f"{dims.get('popularity', 0):.0f} | {dims.get('capital_flow', 0):.0f} | "
            f"{dims.get('technical', 0):.0f} | {dims.get('concept', 0):.0f} | "
            f"{dims.get('institutional', 0):.0f} | {p.get('reason_short', '')} | "
            f"{p.get('risk_level', '')} |"
        )
    tide = {}
    for p in predictions:
        if p.get("capital_tide"):
            tide = p.get("capital_tide")
            break
    if tide:
        lines.extend([
            "",
            "## 资金潮汐判断",
            "",
            f"- 阶段：{tide.get('phase', '未知')}",
            f"- 策略倾向：{tide.get('strategy_bias', '')}",
            f"- 判断依据：{tide.get('reason', '')}",
        ])

    lines.extend(["", "## Top5 交易策略", ""])
    for p in predictions[:5]:
        strategy = p.get("trading_strategy", {})
        lines.append(f"### {p.get('rank')}、{p.get('name', '')}（{p.get('ts_code', '')}）")
        lines.append(f"- 买入时机：{strategy.get('buy_timing', '缺少盘中确认，策略可信度下降。')}")
        lines.append(f"- 仓位建议：{strategy.get('position_suggestion', '谨慎观察。')}")
        lines.append(f"- 触发条件：{'；'.join(strategy.get('entry_conditions', []))}")
        lines.append(f"- 止盈策略：{'；'.join(strategy.get('take_profit_strategy', []))}")
        lines.append(f"- 止损策略：{'；'.join(strategy.get('stop_loss_strategy', []))}")
        lines.append(f"- 失效条件：{'；'.join(strategy.get('invalid_conditions', []))}")
        lines.append("")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
