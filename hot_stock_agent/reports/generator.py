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
    """生成 top20_full.json + top20_claude.json + prediction.md"""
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

    # ── top20_claude.json（仅维度分 + 标签，不传原始指标）──
    claude_predictions = []
    for p in predictions[:settings.OUTPUT_TOP_N]:
        claude_predictions.append({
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
        })

    claude_data = {**header, "predictions": claude_predictions}
    if watch_list:
        claude_data["watch_list"] = watch_list

    claude_path = output_dir / "top20_claude.json"
    with open(claude_path, "w", encoding="utf-8") as f:
        json.dump(claude_data, f, ensure_ascii=False, indent=2, cls=NpEncoder)
    console.print(f"[green]top20_claude.json → {claude_path}[/green]")

    # ── prediction.md ──
    md_path = output_dir / "prediction.md"
    _write_markdown_report(predictions, market_context, reference_date, mode, cycle, defense_mode, md_path)
    console.print(f"[green]prediction.md → {md_path}[/green]")

    return full_data, claude_data


def print_risk_panels(predictions: list):
    """终端输出高风险 + Alpha 特例的 Rich Panel"""
    for p in predictions:
        if p.get("risk_level") == "高" or p.get("conflict_alerts"):
            flags = ", ".join(p.get("risk_flags", []))
            conflicts = ", ".join(p.get("conflict_alerts", []))
            body = f"风险标签: [{flags}]\n维度冲突: {conflicts}" if conflicts else f"风险标签: [{flags}]"
            panel = Panel(
                body,
                title=f"高风险管理: {p.get('ts_code')} {p.get('name')}",
                border_style="red",
                padding=(0, 1),
            )
            console.print(panel)

        if p.get("is_alpha"):
            panel = Panel(
                f"[GOLDEN ALPHA] 类型 {p.get('alpha_type')}",
                title=f"{p.get('ts_code')} {p.get('name')}",
                border_style="yellow",
                padding=(0, 1),
            )
            console.print(panel)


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
    for p in predictions[:settings.FINAL_TOP_N]:
        dims = p.get("dimensions", {})
        lines.append(
            f"| {p['rank']} | {p['ts_code']} | {p.get('name', '')} | {p.get('total_score', 0):.1f} | "
            f"{dims.get('popularity', 0):.0f} | {dims.get('capital_flow', 0):.0f} | "
            f"{dims.get('technical', 0):.0f} | {dims.get('concept', 0):.0f} | "
            f"{dims.get('institutional', 0):.0f} | {p.get('reason_short', '')} | "
            f"{p.get('risk_level', '')} |"
        )
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
