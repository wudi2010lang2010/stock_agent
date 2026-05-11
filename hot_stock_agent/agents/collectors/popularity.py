"""Popularity data collection: ths_hot + dc_hot + limit_list_d (akshare fallback)"""
from ...utils import tushare_client as tc


def collect(candidate_pool: list, trade_date: str) -> dict:
    result = {"ths_hot": None, "dc_hot": None, "limit_list": None}

    df = tc.get_ths_hot(trade_date)
    if df is not None and not df.empty:
        df = df[df["ts_code"].isin(candidate_pool)]
        result["ths_hot"] = df
        print(f"[popularity] ths_hot: {len(df)} rows")

    df = tc.get_dc_hot(trade_date)
    if df is not None and not df.empty:
        df = df[df["ts_code"].isin(candidate_pool)]
        result["dc_hot"] = df
        print(f"[popularity] dc_hot: {len(df)} rows")

    # limit_list_d with akshare fallback
    df = tc.get_limit_list_d_all(trade_date)
    if df is None or df.empty:
        print(f"[popularity] tushare limit_list_d rate limited, trying akshare...")
        from ...utils.akshare_client import get_lhb_detail
        df = get_lhb_detail(trade_date)
    if df is not None and not df.empty:
        df = df[df["ts_code"].isin(candidate_pool)] if "ts_code" in df.columns else df
        result["limit_list"] = df
        print(f"[popularity] limit_list: {len(df)} rows")

    return result
