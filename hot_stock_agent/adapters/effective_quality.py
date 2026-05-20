"""Effective quality — capability-based judgment. Replaces raw-missing-only logic."""
from __future__ import annotations

REQUIRED_CAPABILITIES = {
    "ohlcv_snapshot": {
        "primary": "daily", "fallback": "ths_market",
        "coverage": "full", "core": True,
    },
    "turnover_volume": {
        "primary": "daily", "fallback": "ths_market",
        "coverage": "full", "core": True,
    },
    "sector_ranking": {
        "primary": "dc_concept", "fallback": "ths_sector",
        "coverage": "full", "core": True,
    },
    "limit_up_detection": {
        "primary": "limit_list_d_all", "fallback": "ths_astock",
        "coverage": "full", "core": True,
    },
    "hot_ranking": {
        "primary": "dc_hot", "fallback": "ths_astock",
        "coverage": "full", "core": False,
    },
    "northbound_detail": {
        "primary": "hsgt_top10", "fallback": None,
        "coverage": "none", "core": False,
    },
    "historical_daily_series": {
        "primary": "daily", "fallback": None,
        "coverage": "none", "core": False,
    },
    "research_report": {
        "primary": "report_rc", "fallback": "ths_report",
        "coverage": "full", "core": False,
    },
}


def compute_effective_quality(
    raw_missing: list[str],
    collector_results: dict = None,
    fallback_available: list[str] = None,
    fallback_failed: list[str] = None,
    popularity_coverage_ratio: float = 1.0,
    market_context_quality: str = "high",
    concept_available_ratio: float = 1.0,
) -> dict:
    fallback_available = fallback_available or []
    fallback_failed = fallback_failed or []

    raw_missing_set = set(raw_missing)
    fallback_attempted = []

    core_missing_after = []
    non_core_missing_after = []
    fallback_coverage = "full"

    for cap_name, cap in REQUIRED_CAPABILITIES.items():
        primary = cap["primary"]
        fallback_src = cap.get("fallback")
        is_core = cap.get("core", True)
        coverage = cap.get("coverage", "none")

        primary_missing = primary in raw_missing_set
        if not primary_missing:
            continue

        rescuer = fallback_src if fallback_src and fallback_src in fallback_available else None
        if rescuer:
            fallback_attempted.append({"capability": cap_name, "fallback": rescuer, "available": True})
            if coverage == "none":
                non_core_missing_after.append(cap_name)
            continue

        if fallback_src and fallback_src in fallback_failed:
            fallback_attempted.append({"capability": cap_name, "fallback": fallback_src, "available": False})
        else:
            fallback_attempted.append({"capability": cap_name, "fallback": fallback_src, "available": False})

        if is_core:
            core_missing_after.append(cap_name)
            fallback_coverage = "none"
        else:
            non_core_missing_after.append(cap_name)
            if coverage == "none" and fallback_coverage != "none":
                fallback_coverage = "partial"

    if core_missing_after:
        status = "low"
        affects = ["核心能力不可用，不允许输出Top3执行策略"]
    elif non_core_missing_after:
        status = "degraded"
        affects = _build_affects(non_core_missing_after)
    elif market_context_quality == "low":
        status = "degraded"
        affects = ["market_context 质量不足（涨跌家数/成交额缺失）"]
    else:
        status = "high"
        affects = []

    # Hot ranking: fallback may be available but actual stock-level coverage might be partial
    if (popularity_coverage_ratio < 1.0 or concept_available_ratio < 0.5) and fallback_coverage == "full":
        fallback_coverage = "partial"

    return {
        "raw_missing_components": list(raw_missing_set),
        "fallback_attempted": fallback_attempted,
        "fallback_available": [f["fallback"] for f in fallback_attempted if f["available"]],
        "fallback_failed": [f["fallback"] for f in fallback_attempted if not f["available"]],
        "fallback_coverage": fallback_coverage,
        "core_missing_after_fallback": core_missing_after,
        "non_core_missing_after_fallback": non_core_missing_after,
        "status": status,
        "affects": affects,
    }


def _build_affects(missing_caps: list[str]) -> list[str]:
    mapping = {
        "hot_ranking": "热度维度降级",
        "northbound_detail": "北向资金细节缺失",
        "historical_daily_series": "多日历史数据缺失",
        "research_report": "机构研报维度降级",
    }
    return [mapping.get(c, c) for c in missing_caps]
