"""Candidate pool builder: ladder boards + dual hot-lists + active anomalies -> union dedup"""
import time
import pandas as pd
from typing import List
from ..utils import tushare_client as tc
from ..config import settings


def build_candidate_pool(trade_date: str) -> List[str]:
    result = build_candidate_pool_with_meta(trade_date)
    return result["candidates"]


def build_candidate_pool_with_meta(trade_date: str, overnight_context: dict = None) -> dict:
    """Build candidate pool (~120-150 stocks).
    Sources: limit_list + ths_hot Top50 + dc_hot Top50 + turnover Top200 U vol_ratio Top200.
    When API sources are unavailable (rate limited), expands active pool to compensate."""
    candidate_meta = {}
    source_count = 0
    order_counter = 0
    print(f"[supervisor] Building candidate pool, trade_date={trade_date}")

    # 1. Limit-up ladder (>= 2 consecutive)
    try:
        limit_df = tc.get_limit_list_d_cached(trade_date)
        limit_source = "limit_up"
        limit_confidence = 1.0
        limit_reason = "涨停/连板来源"
        if limit_df is None or limit_df.empty:
            from ..utils.iwencai_client import get_limit_up_candidates
            limit_df = get_limit_up_candidates(trade_date)
            limit_source = "iwencai_limit_up"
            limit_confidence = 0.9
            limit_reason = "SkillHub涨停/连板来源"
        if limit_df is not None and not limit_df.empty:
            limit_codes = _limit_codes(limit_df)
            for code in limit_codes:
                order_counter = _add_candidate(
                    candidate_meta, code, limit_source, "A", limit_confidence, limit_reason, order_counter
                )
            source_count += 1
            print(f"[supervisor] Limit pool ({limit_source}): {len(limit_codes)} stocks")
    except Exception as e:
        print(f"[supervisor] Ladder pool failed: {e}")

    # 2. THS hot list Top 50
    try:
        ths_df = tc.get_ths_hot(trade_date)
        ths_source = "ths_hot"
        ths_reason = "同花顺热榜来源"
        if ths_df is None or ths_df.empty:
            from ..utils.ths_client import get_hot_stocks
            ths_df = get_hot_stocks(_date_dash(trade_date))
            ths_source = "ths_hot_zero_auth"
            ths_reason = "同花顺零鉴权热榜来源"
        if ths_df is not None and not ths_df.empty:
            if "rank" in ths_df.columns:
                ths_df = ths_df[ths_df["rank"] <= settings.CANDIDATE_HOT_TOP_N]
            ths_codes = ths_df["ts_code"].tolist()
            for code in ths_codes:
                order_counter = _add_candidate(
                    candidate_meta, code, ths_source, "B", 0.8, ths_reason, order_counter
                )
            source_count += 1
            print(f"[supervisor] THS hot ({ths_source}): {len(ths_codes)} stocks")
    except Exception as e:
        print(f"[supervisor] THS hot failed: {e}")

    # 3. DC hot list Top 50
    try:
        dc_hot_df = tc.get_dc_hot(trade_date)
        if dc_hot_df is not None and not dc_hot_df.empty:
            if "rank" in dc_hot_df.columns:
                dc_hot_df = dc_hot_df[dc_hot_df["rank"] <= settings.CANDIDATE_HOT_TOP_N]
            dc_codes = dc_hot_df["ts_code"].tolist()
            for code in dc_codes:
                order_counter = _add_candidate(
                    candidate_meta, code, "dc_hot", "B", 0.75, "东方财富热榜来源", order_counter
                )
            source_count += 1
            print(f"[supervisor] DC hot: {len(dc_codes)} stocks")
    except Exception as e:
        print(f"[supervisor] DC hot failed: {e}")

    # 4. Active anomalies: turnover + vol_ratio. Expand range when other sources are down.
    degraded = source_count < 2
    top_n = settings.CANDIDATE_ACTIVE_TOP_N_DEGRADED if degraded else settings.CANDIDATE_ACTIVE_TOP_N_NORMAL
    try:
        db_df = tc.get_daily_basic_cached(trade_date)
        if db_df is not None and not db_df.empty:
            db_df = db_df[~db_df["ts_code"].str.endswith(".BJ")]
            turnover_top = db_df.nlargest(top_n, "turnover_rate")["ts_code"].tolist()
            for code in turnover_top:
                order_counter = _add_candidate(
                    candidate_meta, code, "turnover_top", "C", 0.45, "高换手率活跃异动", order_counter
                )
            vr_top = db_df.nlargest(top_n, "volume_ratio")["ts_code"].tolist()
            for code in vr_top:
                order_counter = _add_candidate(
                    candidate_meta, code, "volume_ratio_top", "C", 0.40, "高量比活跃异动", order_counter
                )
            source_count += 1
            print(f"[supervisor] Active (Top{top_n}): turnover {len(turnover_top)} + vr {len(vr_top)} (ex-BJ)")
    except Exception as e:
        print(f"[supervisor] Active pool failed: {e}")

    context_candidates = (overnight_context or {}).get("context_candidates", [])
    for item in context_candidates:
        code = item.get("ts_code", "")
        source = item.get("source", "overnight_context")
        tier = item.get("tier", "D")
        confidence = float(item.get("confidence", 0.6))
        reason = item.get("reason", "盘前上下文来源")
        order_counter = _add_candidate(candidate_meta, code, source, tier, confidence, reason, order_counter)
    if context_candidates:
        source_count += 1
        print(f"[supervisor] Context candidates: {len(context_candidates)} stocks")

    candidates = _rank_candidates(candidate_meta)
    print(f"[supervisor] Raw pool: {len(candidates)} stocks ({source_count}/4 sources available)")

    candidates = apply_filters(candidates, trade_date, degraded=degraded)
    candidate_meta = {code: candidate_meta[code] for code in candidates if code in candidate_meta}
    print(f"[supervisor] Filtered pool: {len(candidates)} stocks")

    return {
        "candidates": candidates,
        "meta": candidate_meta,
        "source_count": source_count,
        "degraded": degraded,
    }


def _limit_codes(limit_df: pd.DataFrame) -> list:
    if "ts_code" not in limit_df.columns:
        return []
    if "limit" in limit_df.columns:
        limit_df = limit_df[limit_df["limit"] == "U"]
    if "limit_times" in limit_df.columns:
        ordered = limit_df.sort_values("limit_times", ascending=False)
    else:
        ordered = limit_df
    return ordered["ts_code"].dropna().astype(str).drop_duplicates().tolist()


def _date_dash(trade_date: str) -> str:
    if len(trade_date) == 8 and trade_date.isdigit():
        return f"{trade_date[:4]}-{trade_date[4:6]}-{trade_date[6:]}"
    return trade_date


def _add_candidate(meta: dict, code: str, source: str, tier: str, confidence: float, reason: str, order: int) -> int:
    if not code or code.endswith(".BJ"):
        return order
    if code not in meta:
        meta[code] = {
            "candidate_sources": [],
            "candidate_tier": tier,
            "source_confidence": confidence,
            "why_in_pool": [],
            "first_seen_order": order,
        }
        order += 1
    item = meta[code]
    if source not in item["candidate_sources"]:
        item["candidate_sources"].append(source)
    if reason not in item["why_in_pool"]:
        item["why_in_pool"].append(reason)
    if _tier_rank(tier) < _tier_rank(item["candidate_tier"]):
        item["candidate_tier"] = tier
    item["source_confidence"] = round(max(item["source_confidence"], confidence), 2)
    return order


def _tier_rank(tier: str) -> int:
    return {"A": 0, "B": 1, "D": 2, "E": 3, "C": 4}.get(tier, 9)


def _rank_candidates(meta: dict) -> list:
    return sorted(
        meta.keys(),
        key=lambda code: (
            _tier_rank(meta[code]["candidate_tier"]),
            -meta[code]["source_confidence"],
            meta[code]["first_seen_order"],
            code,
        ),
    )


def apply_filters(codes: List[str], trade_date: str, degraded: bool = False) -> List[str]:
    """Filter: remove ST, BJ, suspended, low-liquidity.
    When degraded=True (few API sources), lower thresholds to keep more candidates."""
    if not codes:
        return []

    try:
        basic_df = tc.get_stock_basic_cached()
    except Exception:
        return codes

    if basic_df is None or basic_df.empty:
        return codes

    basic_df = basic_df[basic_df["ts_code"].isin(codes)]
    basic_map = basic_df.set_index("ts_code").to_dict("index")

    # Remove BJ
    filtered = [c for c in codes if not c.endswith(".BJ")]
    # Remove ST (name contains ST or *ST)
    filtered = [c for c in filtered if "ST" not in basic_map.get(c, {}).get("name", "")]

    # Dynamic liquidity filter
    min_amount = settings.CANDIDATE_MIN_AMOUNT / 5 if degraded else settings.CANDIDATE_MIN_AMOUNT  # 1000w when degraded
    min_turnover = settings.CANDIDATE_MIN_TURNOVER / 2 if degraded else settings.CANDIDATE_MIN_TURNOVER

    try:
        db_df = tc.get_daily_basic_batch(trade_date, filtered)
        if db_df is not None and not db_df.empty:
            db_map = db_df.set_index("ts_code")
            result = []
            for c in filtered:
                if c in db_map.index:
                    row = db_map.loc[c]
                    turnover = float(row.get("turnover_rate", 0))
                    circ_mv = float(row.get("circ_mv", 0))
                    amount = circ_mv * turnover / 100  # circ_mv(万) * turnover(%)/100 = 成交额(万)
                    if amount < min_amount:
                        continue
                    if turnover < min_turnover:
                        continue
                result.append(c)
            filtered = result
    except Exception:
        pass

    filtered = _filter_blacklist(filtered)
    return filtered


def _filter_blacklist(codes: List[str]) -> List[str]:
    """Remove blacklisted stocks"""
    from ..utils.formatters import load_json
    bl = load_json(settings.BLACKLIST_FILE)
    if not bl:
        return codes
    blacklisted = set()
    today = pd.Timestamp.now()
    for item in bl.get("entries", []):
        ts_code = item.get("ts_code", "")
        released = item.get("released", False)
        if released:
            continue
        try:
            added_dt = pd.Timestamp(item.get("added_date", ""))
            if (today - added_dt).days <= settings.CANDIDATE_BLACKLIST_TTL_DAYS:
                blacklisted.add(ts_code)
        except Exception:
            pass
    return [c for c in codes if c not in blacklisted]


def run_collectors(
    candidate_pool: list,
    trade_date: str,
    prev_date: str,
    prev_date2: str,
    include_concept: bool = True,
    collector_order: list | None = None,
    market_context_basis_date: str | None = None,
    market_context_basis_label: str = "",
    log_fn=None,
) -> dict:
    """Sequential collector execution"""
    results = {}
    meta = {"collectors": {}}
    shared = {}
    use_shared_north_flow = collector_order is None

    def get_shared_north_flow():
        if "north_flow" not in shared:
            from ..utils.ths_client import get_north_flow
            shared["north_flow"] = get_north_flow()
        return shared["north_flow"]

    if collector_order is None:
        collector_order = [
            ("popularity",      _collect_popularity),
            ("capital_flow",    _collect_capital_flow),
            ("technical",       _collect_technical),
            ("market_context",  _collect_market_context),
            ("institutional",   _collect_institutional),
        ]
        if include_concept:
            collector_order.insert(3, ("concept", _collect_concept))
    collector_labels = {
        "popularity": "人气热度(换手/成交/关注度)",
        "capital_flow": "资金流(北向/主力/大单)",
        "technical": "技术指标(均线/量价/MACD)",
        "market_context": "大盘环境(指数/涨跌比/情绪)",
        "institutional": "机构动向(龙虎榜/研报/调研)",
        "concept": "题材概念(板块归属/热度)",
    }
    for name, fn in collector_order:
        started = time.perf_counter()
        label = collector_labels.get(name, name)
        print(f"[collector] {name} start")
        if log_fn:
            log_fn(f"  -> 正在采集{label}...")
        try:
            if name == "market_context":
                kwargs = {"north_flow": get_shared_north_flow() if use_shared_north_flow else None}
                if market_context_basis_date or market_context_basis_label:
                    kwargs["basis_date"] = market_context_basis_date
                    kwargs["basis_label"] = market_context_basis_label
                results[name] = fn(candidate_pool, trade_date, prev_date, prev_date2, **kwargs)
            elif use_shared_north_flow and name == "capital_flow":
                results[name] = fn(
                    candidate_pool,
                    trade_date,
                    prev_date,
                    prev_date2,
                    north_flow=get_shared_north_flow(),
                )
            else:
                results[name] = fn(candidate_pool, trade_date, prev_date, prev_date2)
            elapsed = time.perf_counter() - started
            print(f"[collector] {name} done in {elapsed:.1f}s")
            if log_fn:
                log_fn(f"  <- {label} 完成 ({elapsed:.1f}s)")
            meta["collectors"][name] = {
                "elapsed_seconds": round(elapsed, 2),
                "status": "success",
                "datasets": _collector_dataset_status(results[name]),
            }
        except Exception as e:
            elapsed = time.perf_counter() - started
            print(f"[{name}] Collector failed: {e}")
            print(f"[collector] {name} failed in {elapsed:.1f}s")
            if log_fn:
                log_fn(f"  !! {label} 失败: {e}")
            results[name] = None
            meta["collectors"][name] = {
                "elapsed_seconds": round(elapsed, 2),
                "status": "failed",
                "error": str(e)[:120],
                "datasets": {},
            }
    results["_meta"] = meta
    return results


def _collector_dataset_status(data) -> dict:
    if not isinstance(data, dict):
        return {}
    return {key: _dataset_status(value) for key, value in data.items()}


def _dataset_status(value) -> dict:
    if value is None:
        return {"status": "missing", "rows": 0}
    if isinstance(value, dict):
        return {"status": "available" if value else "missing", "rows": len(value)}
    rows = len(value) if hasattr(value, "__len__") else 0
    empty = bool(getattr(value, "empty", False))
    return {"status": "missing" if empty or rows == 0 else "available", "rows": rows}


def _collect_popularity(pool, trade_date, prev_date, prev_date2):
    from .collectors.popularity import collect
    return collect(pool, trade_date)

def _collect_capital_flow(pool, trade_date, prev_date, prev_date2, north_flow=None):
    from .collectors.capital_flow import collect
    return collect(pool, trade_date, prev_date, prev_date2, north_flow=north_flow)

def _collect_technical(pool, trade_date, prev_date, prev_date2):
    from .collectors.technical import collect
    return collect(pool, trade_date)

def _collect_concept(pool, trade_date, prev_date, prev_date2):
    from .collectors.concept import collect
    return collect(pool, trade_date)

def _collect_market_context(pool, trade_date, prev_date, prev_date2, north_flow=None, basis_date=None, basis_label=""):
    from .collectors.market_context import collect
    ctx = collect(pool, basis_date or trade_date, north_flow=north_flow)
    ctx.trade_date = trade_date
    ctx.data_basis_date = basis_date or trade_date
    ctx.data_basis_label = basis_label
    return ctx

def _collect_institutional(pool, trade_date, prev_date, prev_date2):
    from .collectors.institutional import collect
    return collect(pool, trade_date)
