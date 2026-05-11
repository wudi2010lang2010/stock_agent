"""Candidate pool builder: ladder boards + dual hot-lists + active anomalies -> union dedup"""
import pandas as pd
from typing import List
from ..utils import tushare_client as tc
from ..config import settings


def build_candidate_pool(trade_date: str) -> List[str]:
    """Build candidate pool (~120-150 stocks).
    Sources: limit_list + ths_hot Top50 + dc_hot Top50 + turnover Top200 U vol_ratio Top200.
    When API sources are unavailable (rate limited), expands active pool to compensate."""
    candidates = set()
    source_count = 0
    print(f"[supervisor] Building candidate pool, trade_date={trade_date}")

    # 1. Limit-up ladder (>= 2 consecutive)
    try:
        limit_df = tc.get_limit_list_d(trade_date)
        if limit_df is not None and not limit_df.empty:
            ladder = limit_df.groupby("ts_code").size().reset_index(name="count")
            ladder_codes = ladder[ladder["count"] >= 2]["ts_code"].tolist()
            candidates.update(ladder_codes)
            source_count += 1
            print(f"[supervisor] Ladder pool: {len(ladder_codes)} stocks")
    except Exception as e:
        print(f"[supervisor] Ladder pool failed: {e}")

    # 2. THS hot list Top 50
    try:
        ths_df = tc.get_ths_hot(trade_date)
        if ths_df is not None and not ths_df.empty:
            if "rank" in ths_df.columns:
                ths_df = ths_df[ths_df["rank"] <= 50]
            ths_codes = ths_df["ts_code"].tolist()
            candidates.update(ths_codes)
            source_count += 1
            print(f"[supervisor] THS hot: {len(ths_codes)} stocks")
    except Exception as e:
        print(f"[supervisor] THS hot failed: {e}")

    # 3. DC hot list Top 50
    try:
        dc_hot_df = tc.get_dc_hot(trade_date)
        if dc_hot_df is not None and not dc_hot_df.empty:
            if "rank" in dc_hot_df.columns:
                dc_hot_df = dc_hot_df[dc_hot_df["rank"] <= 50]
            dc_codes = dc_hot_df["ts_code"].tolist()
            candidates.update(dc_codes)
            source_count += 1
            print(f"[supervisor] DC hot: {len(dc_codes)} stocks")
    except Exception as e:
        print(f"[supervisor] DC hot failed: {e}")

    # 4. Active anomalies: turnover + vol_ratio. Expand range when other sources are down.
    top_n = 200 if source_count < 2 else 100
    try:
        db_df = tc.get_daily_basic(trade_date)
        if db_df is not None and not db_df.empty:
            db_df = db_df[~db_df["ts_code"].str.endswith(".BJ")]
            turnover_top = db_df.nlargest(top_n, "turnover_rate")["ts_code"].tolist()
            candidates.update(turnover_top)
            vr_top = db_df.nlargest(top_n, "volume_ratio")["ts_code"].tolist()
            candidates.update(vr_top)
            source_count += 1
            print(f"[supervisor] Active (Top{top_n}): turnover {len(turnover_top)} + vr {len(vr_top)} (ex-BJ)")
    except Exception as e:
        print(f"[supervisor] Active pool failed: {e}")

    print(f"[supervisor] Raw pool: {len(candidates)} stocks ({source_count}/4 sources available)")

    degraded = source_count < 2
    candidates = apply_filters(list(candidates), trade_date, degraded=degraded)
    print(f"[supervisor] Filtered pool: {len(candidates)} stocks")

    return candidates


def apply_filters(codes: List[str], trade_date: str, degraded: bool = False) -> List[str]:
    """Filter: remove ST, BJ, suspended, low-liquidity.
    When degraded=True (few API sources), lower thresholds to keep more candidates."""
    if not codes:
        return []

    try:
        basic_df = tc.get_stock_basic()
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


def run_collectors(candidate_pool: list, trade_date: str, prev_date: str, prev_date2: str) -> dict:
    """Sequential collector execution"""
    results = {}
    collector_order = [
        ("popularity",      _collect_popularity),
        ("capital_flow",    _collect_capital_flow),
        ("technical",       _collect_technical),
        ("concept",         _collect_concept),
        ("market_context",  _collect_market_context),
        ("institutional",   _collect_institutional),
    ]
    for name, fn in collector_order:
        try:
            results[name] = fn(candidate_pool, trade_date, prev_date, prev_date2)
        except Exception as e:
            print(f"[{name}] Collector failed: {e}")
            results[name] = None
    return results


def _collect_popularity(pool, trade_date, prev_date, prev_date2):
    from .collectors.popularity import collect
    return collect(pool, trade_date)

def _collect_capital_flow(pool, trade_date, prev_date, prev_date2):
    from .collectors.capital_flow import collect
    return collect(pool, trade_date, prev_date, prev_date2)

def _collect_technical(pool, trade_date, prev_date, prev_date2):
    from .collectors.technical import collect
    return collect(pool, trade_date)

def _collect_concept(pool, trade_date, prev_date, prev_date2):
    from .collectors.concept import collect
    return collect(pool, trade_date)

def _collect_market_context(pool, trade_date, prev_date, prev_date2):
    from .collectors.market_context import collect
    return collect(pool, trade_date)

def _collect_institutional(pool, trade_date, prev_date, prev_date2):
    from .collectors.institutional import collect
    return collect(pool, trade_date)
