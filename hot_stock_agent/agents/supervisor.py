"""候选池构建：连板+双热榜+活跃异动 → 并集去重"""
import pandas as pd
from typing import List
from ..utils import tushare_client as tc
from ..config import settings


def build_candidate_pool(trade_date: str) -> List[str]:
    """
    构建候选池，返回 ~120-150 只去重股票列表
    来源：连板池 + 同花顺热榜 Top 50 + 东财热榜 Top 50 + 换手率 Top 50 ∪ 量比 Top 50
    """
    candidates = set()
    print(f"[supervisor] 开始构建候选池, trade_date={trade_date}")

    # 1. 连板池（涨停数 ≥ 2）
    try:
        limit_df = tc.get_limit_list_d(trade_date)
        if limit_df is not None and not limit_df.empty:
            ladder = limit_df.groupby("ts_code").size().reset_index(name="count")
            ladder_codes = ladder[ladder["count"] >= 2]["ts_code"].tolist()
            candidates.update(ladder_codes)
            print(f"[supervisor] 连板池: {len(ladder_codes)} 只")
    except Exception as e:
        print(f"[supervisor] 连板池获取失败: {e}")

    # 2. 同花顺热榜 Top 50
    try:
        ths_df = tc.get_ths_hot(trade_date)
        if ths_df is not None and not ths_df.empty:
            if "rank" in ths_df.columns:
                ths_df = ths_df[ths_df["rank"] <= 50]
            ths_codes = ths_df["ts_code"].tolist()
            candidates.update(ths_codes)
            print(f"[supervisor] 同花顺热榜: {len(ths_codes)} 只")
    except Exception as e:
        print(f"[supervisor] 同花顺热榜获取失败: {e}")

    # 3. 东财热榜 Top 50
    try:
        dc_hot_df = tc.get_dc_hot(trade_date)
        if dc_hot_df is not None and not dc_hot_df.empty:
            if "rank" in dc_hot_df.columns:
                dc_hot_df = dc_hot_df[dc_hot_df["rank"] <= 50]
            dc_codes = dc_hot_df["ts_code"].tolist()
            candidates.update(dc_codes)
            print(f"[supervisor] 东财热榜: {len(dc_codes)} 只")
    except Exception as e:
        print(f"[supervisor] 东财热榜获取失败: {e}")

    # 4. 活跃异动：换手率 Top 50 + 量比 Top 50
    try:
        db_df = tc.get_daily_basic(trade_date)
        if db_df is not None and not db_df.empty:
            db_df = db_df[~db_df["ts_code"].str.endswith(".BJ")]
            turnover_top = db_df.nlargest(100, "turnover_rate")["ts_code"].tolist()
            candidates.update(turnover_top)
            vr_top = db_df.nlargest(100, "volume_ratio")["ts_code"].tolist()
            candidates.update(vr_top)
            print(f"[supervisor] 活跃异动: 换手 {len(turnover_top)} + 量比 {len(vr_top)} (已去BJ)")
    except Exception as e:
        print(f"[supervisor] 活跃异动获取失败: {e}")

    print(f"[supervisor] 候选池初步: {len(candidates)} 只（去重前）")

    candidates = apply_filters(list(candidates), trade_date)
    print(f"[supervisor] 候选池过滤后: {len(candidates)} 只")

    return candidates


def apply_filters(codes: List[str], trade_date: str) -> List[str]:
    """过滤：剔除 ST、北交所、停牌、低流动性"""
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

    filtered = [c for c in codes if not c.endswith(".BJ")]
    filtered = [c for c in filtered if "ST" not in basic_map.get(c, {}).get("name", "")]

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
                    amount = circ_mv * turnover
                    if amount < settings.CANDIDATE_MIN_AMOUNT:
                        continue
                    if turnover < settings.CANDIDATE_MIN_TURNOVER:
                        continue
                result.append(c)
            filtered = result
    except Exception as e:
        print(f"[supervisor] 流动性过滤异常: {e}")

    filtered = _filter_blacklist(filtered)
    return filtered


def _filter_blacklist(codes: List[str]) -> List[str]:
    """剔除黑名单中的股票"""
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


# ── Pipeline 编排 ──

def run_collectors(candidate_pool: list, trade_date: str, prev_date: str, prev_date2: str) -> dict:
    """顺序执行所有 Collector，返回采集结果字典"""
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
            print(f"[{name}] 采集失败: {e}")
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
