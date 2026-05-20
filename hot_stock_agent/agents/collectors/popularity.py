"""Popularity: 同花顺热点(primary) + dc_hot + limit_list (akshare backup).

ths_hot 已废弃 — 同花顺热点接口提供题材归因 reason tags, 完全替代。
"""
from ...utils import tushare_client as tc


def collect(candidate_pool: list, trade_date: str) -> dict:
    result = {"ths_hot": None, "dc_hot": None, "limit_list": None}

    # ── V3.17: SkillHub hot first (fast, reliable) ──
    ths_hot_df = _ths_astock_hot_fallback(candidate_pool)
    if ths_hot_df is not None and not ths_hot_df.empty:
        result["dc_hot"] = ths_hot_df
        result["ths_hot"] = ths_hot_df  # Use same data for ths_hot
        print(f"[popularity] ths_astock hot primary: {len(ths_hot_df)} rows")

    # 同花顺热点 (fallback if SkillHub didn't provide reason tags)
    if result["ths_hot"] is None:
        from ...utils.ths_client import get_hot_stocks
        df = get_hot_stocks()
        if df is not None and not df.empty:
            df = df[df["ts_code"].isin(candidate_pool)]
            result["ths_hot"] = df
            print(f"[popularity] ths_hot: {len(df)} rows (同花顺热点)")

    # 东财热榜 (fallback if SkillHub failed)
    if result["dc_hot"] is None:
        df = tc.get_dc_hot_cached(trade_date)
        if df is not None and not df.empty:
            df = df[df["ts_code"].isin(candidate_pool)]
            result["dc_hot"] = df
            print(f"[popularity] dc_hot: {len(df)} rows")

    # 涨跌停 (tushare → akshare backup)
    df = tc.get_limit_list_d_all(trade_date)
    if df is None or (hasattr(df, 'empty') and df.empty):
        from ...utils.akshare_client import get_lhb_detail
        df = get_lhb_detail(trade_date)
    if df is not None and not df.empty:
        df = df[df["ts_code"].isin(candidate_pool)] if "ts_code" in df.columns else df
        result["limit_list"] = df
        print(f"[popularity] limit_list: {len(df)} rows")

    return result


def _ths_astock_hot_fallback(candidate_pool: list) -> dict | None:
    try:
        from ...adapters.ths_astock_adapter import ThsAstockAdapter
        adapter = ThsAstockAdapter()
        data = adapter.fetch_hot_stocks(50)
        if isinstance(data, dict) and data.get("status") == "degraded":
            return None
        if data and isinstance(data, list):
            import pandas as pd
            rows = [{"ts_code": s["ts_code"], "name": s.get("name", "")} for s in data if "ts_code" in s]
            df = pd.DataFrame(rows)
            if not df.empty:
                df = df[df["ts_code"].isin(candidate_pool)]
                print(f"[popularity] ths_astock hot fallback: {len(df)} rows")
                return df
    except Exception as e:
        print(f"[popularity] ths_astock fallback failed: {e}")
    return None
