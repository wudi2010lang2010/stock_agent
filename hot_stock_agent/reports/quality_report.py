"""Data quality and timing report for premarket runs."""
import json
from datetime import datetime
from pathlib import Path

from ..utils.local_data_store import concept_detail_path
from ..utils.formatters import NpEncoder
from ..trading.turnover_risk import is_turnover_risk_label


def build_quality_report(
    trade_date: str,
    stage_timings: dict,
    candidate_result: dict,
    collector_results: dict,
    overnight_context: dict,
    predictions: list,
    market_context_quality: str = "high",
    concept_available_count: int = 50,
    theme_radar_quality: dict | None = None,
) -> dict:
    refine_pool = (overnight_context or {}).get("refine_pool", {})
    refine_codes = list((refine_pool.get("reasons_by_code") or {}).keys())
    concept_cache = _inspect_concept_cache(refine_codes)
    collector_timings = _build_collector_timings(collector_results or {})

    top20_quality = []
    for item in (predictions or [])[:20]:
        raw = item.get("raw") or item.get("dimension_scores_raw") or {}
        top20_quality.append({
            "rank": item.get("rank"),
            "ts_code": item.get("ts_code"),
            "name": item.get("name", ""),
            "total_score": item.get("total_score"),
            "dimensions": item.get("dimensions", {}),
            "data_quality": item.get("data_quality", {}),
            "risk_level": item.get("risk_level", ""),
            "risk_flags": item.get("risk_flags", []),
            "has_ths_reason": bool(raw.get("ths_reason")),
            "ths_reason": raw.get("ths_reason", ""),
            "concept_reason_score": raw.get("concept_reason_score"),
            "concept_detail_empty": item.get("ts_code") in concept_cache["empty_concept_codes"],
        })

    collector_data = {}
    for name, data in (collector_results or {}).items():
        if name == "_meta":
            continue
        if not isinstance(data, dict):
            continue
        collector_data[name] = {
            key: _frame_status(value)
            for key, value in data.items()
        }

    concept_avail = concept_cache.get("available_count", 50)  # compute inside, not from param
    global_dq = _compute_global_data_quality(
        stage_timings, candidate_result, collector_results, overnight_context,
        market_context_quality=market_context_quality,
        concept_available_count=concept_avail,
    )

    pop_coverage = _compute_popularity_coverage(predictions or [])
    risks = {
        "high_risk_count": sum(1 for item in (predictions or [])[:20] if item.get("risk_level") == "高"),
        "medium_risk_count": sum(1 for item in (predictions or [])[:20] if item.get("risk_level") == "中"),
        "risk_flags": _count_flags(predictions or []),
        "turnover_risk_flags": _count_turnover_flags(predictions or []),
        "popularity_missing_count": pop_coverage["missing_count"],
        "popularity_coverage_ratio": pop_coverage["coverage_ratio"],
    }

    return {
        "generated_at": datetime.now().strftime("%Y-%m-%dT%H:%M:%S"),
        "trade_date": trade_date,
        "total_elapsed_seconds": round(float(stage_timings.get("total", 0) or 0), 2),
        "candidate_count": len((candidate_result or {}).get("candidates", []) or []),
        "refine_pool_size": int(refine_pool.get("refine_pool_size", 0) or 0),
        "stage_timings": {key: round(float(value), 2) for key, value in (stage_timings or {}).items()},
        "collector_data": collector_data,
        "collector_timings": collector_timings,
        "optimization_hints": _build_optimization_hints(collector_timings),
        "concept_detail": concept_cache,
        "top20_quality": top20_quality,
        "risks": risks,
        "global_data_quality": global_dq,
        "theme_radar_quality": theme_radar_quality or {},
    }


def write_quality_report(
    output_dir: Path,
    trade_date: str,
    stage_timings: dict,
    candidate_result: dict,
    collector_results: dict,
    overnight_context: dict,
    predictions: list,
    market_context_quality: str = "high",
    concept_available_count: int = 50,
    theme_radar_quality: dict | None = None,
) -> dict:
    output_dir.mkdir(parents=True, exist_ok=True)
    report = build_quality_report(
        trade_date,
        stage_timings,
        candidate_result,
        collector_results,
        overnight_context,
        predictions,
        market_context_quality=market_context_quality,
        concept_available_count=concept_available_count,
        theme_radar_quality=theme_radar_quality,
    )
    json_path = output_dir / "data_quality_report.json"
    md_path = output_dir / "data_quality_report.md"
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2, cls=NpEncoder)
    with open(md_path, "w", encoding="utf-8") as f:
        f.write(_render_markdown(report))
    return report


def _inspect_concept_cache(codes: list[str]) -> dict:
    available = []
    empty = []
    missing = []
    for code in codes:
        path = concept_detail_path(code)
        if not path.exists():
            missing.append(code)
            continue
        try:
            with open(path, "r", encoding="utf-8") as f:
                payload = json.load(f)
        except Exception:
            missing.append(code)
            continue
        if isinstance(payload, list) and payload and isinstance(payload[0], dict):
            payload = payload[0]
        if not isinstance(payload, dict):
            missing.append(code)
            continue
        rows = payload.get("rows") or []
        meta = payload.get("meta") or {}
        if meta.get("empty") is True:
            empty.append(code)
        elif rows:
            available.append(code)
        else:
            empty.append(code)
    return {
        "refine_code_count": len(codes),
        "available_count": len(available),
        "empty_count": len(empty),
        "missing_count": len(missing),
        "available_concept_codes": available,
        "empty_concept_codes": empty,
        "missing_concept_codes": missing,
    }


def _frame_status(value) -> dict:
    if value is None:
        return {"status": "missing", "rows": 0}
    if isinstance(value, dict):
        return {"status": "available", "rows": len(value)}
    rows = len(value) if hasattr(value, "__len__") else 0
    empty = bool(getattr(value, "empty", False))
    return {"status": "missing" if empty else "available", "rows": rows}


def _build_collector_timings(collector_results: dict) -> list:
    meta = (collector_results or {}).get("_meta", {})
    collectors = meta.get("collectors", {}) if isinstance(meta, dict) else {}
    timings = []
    for name, item in collectors.items():
        if not isinstance(item, dict):
            continue
        datasets = item.get("datasets", {}) if isinstance(item.get("datasets", {}), dict) else {}
        missing = [
            key for key, value in datasets.items()
            if isinstance(value, dict) and value.get("status") == "missing"
        ]
        timings.append({
            "name": name,
            "elapsed_seconds": round(float(item.get("elapsed_seconds", 0) or 0), 2),
            "status": item.get("status", ""),
            "missing_dataset_count": len(missing),
            "missing_datasets": missing,
        })
    return sorted(timings, key=lambda item: (-item["elapsed_seconds"], item["name"]))


def _build_optimization_hints(collector_timings: list) -> list:
    hints = []
    for item in collector_timings:
        elapsed = item.get("elapsed_seconds", 0)
        missing_count = item.get("missing_dataset_count", 0)
        if elapsed < 5 and missing_count == 0:
            continue
        hints.append({
            "priority": len(hints) + 1,
            "collector": item.get("name", ""),
            "reason": f"耗时 {elapsed} 秒，缺失数据集 {missing_count} 个",
            "suggestion": "优先检查慢接口、缓存命中率和兜底源触发情况",
        })
    return hints


def _count_flags(predictions: list) -> dict:
    counts = {}
    for item in predictions[:20]:
        for flag in item.get("risk_flags", []) or []:
            counts[flag] = counts.get(flag, 0) + 1
    return dict(sorted(counts.items(), key=lambda kv: (-kv[1], kv[0])))


def _count_turnover_flags(predictions: list) -> dict:
    counts = {}
    for item in predictions[:20]:
        for flag in item.get("risk_flags", []) or []:
            if is_turnover_risk_label(flag):
                counts[flag] = counts.get(flag, 0) + 1
    return dict(sorted(counts.items(), key=lambda kv: (-kv[1], kv[0])))


def _compute_popularity_coverage(predictions: list) -> dict:
    top20 = predictions[:20]
    if not top20:
        return {"missing_count": 0, "coverage_ratio": 0.0}
    missing = sum(1 for p in top20 if p.get("dimensions", {}).get("popularity", 0) == 0)
    return {"missing_count": missing, "coverage_ratio": round(1.0 - missing / len(top20), 2)}


def _render_markdown(report: dict) -> str:
    lines = [
        "# 数据质量报告",
        "",
        f"- 交易日：{report.get('trade_date', '')}",
        f"- 总耗时：{report.get('total_elapsed_seconds', 0)} 秒",
        f"- 候选池：{report.get('candidate_count', 0)} 只",
        f"- 精查池：{report.get('refine_pool_size', 0)} 只",
        "",
        "## 阶段耗时",
    ]
    for key, value in report.get("stage_timings", {}).items():
        lines.append(f"- {key}: {value} 秒")

    lines.extend(["", "## Collector 耗时"])
    collector_timings = report.get("collector_timings", [])
    if collector_timings:
        for item in collector_timings:
            missing = ", ".join(item.get("missing_datasets", [])) or "无"
            lines.append(
                f"- {item.get('name')}: {item.get('elapsed_seconds')} 秒，"
                f"状态：{item.get('status')}，缺失：{missing}"
            )
    else:
        lines.append("- 暂无 collector 级耗时数据。")

    lines.extend(["", "## 优化建议"])
    hints = report.get("optimization_hints", [])
    if hints:
        for item in hints:
            lines.append(
                f"- P{item.get('priority')} {item.get('collector')}: "
                f"{item.get('reason')}；{item.get('suggestion')}"
            )
    else:
        lines.append("- 暂无明显工程优化项。")

    concept = report.get("concept_detail", {})
    lines.extend([
        "",
        "## 概念明细",
        f"- 可用：{concept.get('available_count', 0)} 只",
        f"- 空结果：{concept.get('empty_count', 0)} 只",
        f"- 缺失：{concept.get('missing_count', 0)} 只",
    ])
    if concept.get("empty_concept_codes"):
        lines.append(f"- 空结果股票：{', '.join(concept.get('empty_concept_codes', []))}")

    lines.extend(["", "## Top20 数据质量", ""])
    lines.append("| 排名 | 代码 | 名称 | 分数 | 风险 | 概念质量 | 同花顺原因 |")
    lines.append("|---|---|---|---:|---|---|---|")
    for item in report.get("top20_quality", []):
        dq = item.get("data_quality", {})
        lines.append(
            f"| {item.get('rank')} | {item.get('ts_code')} | {item.get('name', '')} | "
            f"{item.get('total_score', 0)} | {item.get('risk_level', '')} | "
            f"{dq.get('concept', '')} | {item.get('ths_reason', '')} |"
        )

    risks = report.get("risks", {})
    # V3.19 主线雷达数据质量
    theme_quality = report.get("theme_radar_quality", {})
    if theme_quality:
        lines.extend([
            "",
            "## V3.19 主线雷达数据质量",
            f"- 昨日成交额排行：{theme_quality.get('turnover_leaders', 'unknown')}",
            f"- Top10 题材标签：{theme_quality.get('top10_theme_labels', 'unknown')}",
            f"- 泛化标签过滤：{theme_quality.get('generic_label_filter', 'unknown')}",
            f"- 盘中持续数据：{theme_quality.get('intraday_continuation', 'unknown')}",
        ])

    gdq = report.get("global_data_quality", {})
    if gdq:
        raw_missing = gdq.get("missing_components", [])
        fallback_coverage = gdq.get("fallback_coverage", "unknown")
        core_after = gdq.get("core_missing_after_fallback", [])
        non_core_after = gdq.get("non_core_missing_after_fallback", [])

        lines.extend([
            "",
            "## 全局数据质量",
            f"- 状态：{gdq.get('status', 'unknown')}",
            f"- fallback 覆盖：{fallback_coverage}",
        ])

        # Raw missing vs fallback table
        if raw_missing:
            lines.extend(["", "### 原始缺失 vs Fallback 覆盖", ""])
            lines.append("| 缺失源 | 替代源 | 状态 |")
            lines.append("|--------|--------|------|")
            fallback_map = {
                "dc_hot": "ths_astock (hot via ths_client)",
                "daily": "ths_market (via tencent)",
                "dc_concept": "ths_sector (via iwencai)",
                "limit_list_d_all": "ths_astock (limit via iwencai)",
                "hsgt_top10": "无替代源",
            }
            for comp in raw_missing:
                fb = fallback_map.get(comp, "无")
                if comp == "hsgt_top10":
                    covered = "⚠️ 无法覆盖 (非核心)"
                else:
                    covered = "✅ 已覆盖"
                lines.append(f"| {comp} | {fb} | {covered} |")
            lines.append("")

        if core_after:
            lines.append(f"- 核心缺失（fallback后）：{', '.join(str(c) for c in core_after)}")
        if non_core_after:
            lines.append(f"- 非核心缺失（fallback后）：{', '.join(str(c) for c in non_core_after)}")
        affects = gdq.get("affects", [])
        if affects:
            lines.append(f"- 影响：{'; '.join(str(a) for a in affects)}")

    # Popularity coverage
    risks = report.get("risks", {})
    pop_missing = risks.get("popularity_missing_count", 0)
    pop_ratio = risks.get("popularity_coverage_ratio", 0)
    if pop_missing > 0:
        lines.extend([
            "",
            "## 热度覆盖",
            f"- Top20 热度缺失：{pop_missing} 只",
            f"- 覆盖率：{pop_ratio:.0%}",
            f"- 状态：{'⚠️ 部分覆盖，hot_ranking fallback 仅覆盖部分候选' if pop_ratio < 1 else '✅ 完全覆盖'}",
        ])

    # Performance diagnostic for slow collectors
    timings = report.get("collector_timings", [])
    for t in timings:
        if t.get("name") == "technical" and t.get("elapsed_seconds", 0) > 30:
            lines.extend([
                "",
                "## 性能诊断",
                f"- technical collector：{t['elapsed_seconds']}s（超过 30s 阈值）",
                "- 建议：检查 baostock 网络延迟、考虑增加本地缓存命中率、减少候选池大小",
                "- 注：技术指标（MACD/RSI 等）需要多日历史数据，暂时无法完全替代",
            ])
            break
    lines.extend([
        "",
        "## 风险摘要",
        f"- 高风险数量：{risks.get('high_risk_count', 0)}",
        f"- 中风险数量：{risks.get('medium_risk_count', 0)}",
    ])
    if risks.get("risk_flags"):
        for flag, count in risks["risk_flags"].items():
            lines.append(f"- {flag}: {count}")
    if risks.get("turnover_risk_flags"):
        lines.extend(["", "### 换手风险细分"])
        for flag, count in risks["turnover_risk_flags"].items():
            lines.append(f"- {flag}: {count}")
    return "\n".join(lines)


def _compute_global_data_quality(
    stage_timings: dict,
    candidate_result: dict,
    collector_results: dict,
    overnight_context: dict,
    market_context_quality: str = "high",
    concept_available_count: int = 50,
) -> dict:
    meta = (collector_results or {}).get("_meta", {})
    collectors = meta.get("collectors", {}) if isinstance(meta, dict) else {}

    CORE_COLLECTORS = {"market_context", "technical"}
    SECONDARY_COLLECTORS = {"popularity", "capital_flow", "institutional"}

    missing_all = []
    for name in CORE_COLLECTORS | SECONDARY_COLLECTORS:
        info = collectors.get(name, {})
        if not isinstance(info, dict):
            continue
        datasets = info.get("datasets", {}) if isinstance(info.get("datasets", {}), dict) else {}
        status = str(info.get("status", ""))
        if status == "missing":
            missing_all.append(f"{name}_collector")
        for ds_name, ds_info in datasets.items():
            if isinstance(ds_info, dict) and ds_info.get("status") == "missing":
                missing_all.append(ds_name)

    from hot_stock_agent.adapters.effective_quality import compute_effective_quality
    fallback_available = ["ths_market", "ths_sector", "ths_astock", "ths_report"]
    concept_ratio = min(1.0, concept_available_count / 50.0)
    eq = compute_effective_quality(missing_all, collector_results, fallback_available,
                                   market_context_quality=market_context_quality,
                                   concept_available_ratio=concept_ratio)

    return {
        "status": eq["status"],
        "missing_components": eq["raw_missing_components"],
        "core_missing_after_fallback": eq["core_missing_after_fallback"],
        "non_core_missing_after_fallback": eq["non_core_missing_after_fallback"],
        "fallback_coverage": eq["fallback_coverage"],
        "affects": eq["affects"],
    }


def _build_affects(missing: list[str]) -> list[str]:
    affects = []
    for item in missing:
        if item in ("dc_hot", "hsgt_top10", "ths_hot"):
            affects.append("热度维度降级")
        elif item in ("moneyflow_dc", "hsgt_top10"):
            affects.append("资金维度缺榜")
        elif item in ("concept_detail", "dc_concept"):
            affects.append("题材维度降级")
        elif item in ("daily", "factor_pro"):
            affects.append("技术维度降级")
    if not affects:
        affects.append("部分非核心数据缺失")
    return list(dict.fromkeys(affects))
