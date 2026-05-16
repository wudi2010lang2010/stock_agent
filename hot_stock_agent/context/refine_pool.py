"""Build a bounded refinement pool for expensive per-stock enrichment."""


def build_refine_pool(
    sorted_signals: dict,
    candidate_meta: dict,
    max_size: int = 50,
    coarse_top_n: int = 40,
    hot_rank_limit: int = 20,
) -> dict:
    reasons_by_code = {}
    ordered = []

    def add(code: str, reason: str):
        if not code:
            return
        if code not in reasons_by_code:
            reasons_by_code[code] = []
            ordered.append(code)
        if reason not in reasons_by_code[code]:
            reasons_by_code[code].append(reason)

    for code in list(sorted_signals.keys())[:coarse_top_n]:
        add(code, f"粗排Top{coarse_top_n}")

    for code, meta in (candidate_meta or {}).items():
        tier = meta.get("candidate_tier", "")
        sources = meta.get("candidate_sources", [])
        if tier == "A":
            add(code, "A层涨停/连板兜底")
        if tier == "B":
            add(code, "B层热榜兜底")
        if any(src in sources for src in ("ths_hot", "ths_hot_zero_auth", "dc_hot")):
            add(code, "热榜来源兜底")

    for code, signal in sorted_signals.items():
        raw = signal.get("raw", {})
        ths_rank = raw.get("ths_rank")
        dc_rank = raw.get("dc_rank")
        if ths_rank is not None and ths_rank <= hot_rank_limit:
            add(code, f"同花顺热榜Top{hot_rank_limit}")
        if dc_rank is not None and dc_rank <= hot_rank_limit:
            add(code, f"东财热榜Top{hot_rank_limit}")
        if signal.get("capital_flow", 0) >= 75:
            add(code, "资金强势兜底")
        if signal.get("technical", 0) >= 75:
            add(code, "技术强势兜底")

    pool = ordered[:max_size]
    return {
        "codes": pool,
        "meta": {
            "candidate_count": len(sorted_signals),
            "coarse_top_n": coarse_top_n,
            "max_refine_size": max_size,
            "refine_pool_size": len(pool),
            "reasons_by_code": {code: reasons_by_code.get(code, []) for code in pool},
        },
    }
