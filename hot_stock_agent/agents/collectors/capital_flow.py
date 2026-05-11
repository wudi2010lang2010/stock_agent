"""Capital flow collection: moneyflow_dc + hsgt_top10 + margin (akshare fallbacks)"""
import pandas as pd
from ...utils import tushare_client as tc


def collect(candidate_pool: list, trade_date: str, prev_date: str, prev_date2: str) -> dict:
    result = {"moneyflow_dc": None, "moneyflow_dc_3d": None, "hsgt_top10": None, "margin_change": None}

    # moneyflow_dc with akshare fallback
    df = tc.get_moneyflow_dc(trade_date)
    if df is None or df.empty:
        print(f"[capital_flow] tushare moneyflow_dc rate limited, trying akshare...")
        from ...utils.akshare_client import get_stock_fund_flow
        parts = []
        for code in candidate_pool[:10]:  # Sample 10 stocks via akshare (per-stock API)
            fdf = get_stock_fund_flow(code)
            if fdf is not None and not fdf.empty:
                parts.append(fdf)
        if parts:
            df = pd.concat(parts, ignore_index=True)
    if df is not None and not df.empty:
        df = df[df["ts_code"].isin(candidate_pool)] if "ts_code" in df.columns else df
        result["moneyflow_dc"] = df
        if "net_amount" in df.columns:
            mf_dup = df[["ts_code", "net_amount"]].copy()
            mf_dup["net_mf_3d"] = mf_dup["net_amount"]
            result["moneyflow_dc_3d"] = mf_dup
        print(f"[capital_flow] moneyflow_dc: {len(df)} rows")

    # hsgt_top10 with akshare fallback (trigger on None OR empty)
    df = tc.get_hsgt_top10(trade_date)
    if df is None or (hasattr(df, 'empty') and df.empty):
        print(f"[capital_flow] tushare hsgt_top10 unavailable, trying akshare...")
        from ...utils.akshare_client import get_north_flow
        df = get_north_flow(trade_date)
    if df is not None and not df.empty:
        df = df[df["ts_code"].isin(candidate_pool)] if "ts_code" in df.columns else df
        result["hsgt_top10"] = df
        print(f"[capital_flow] hsgt_top10: {len(df)} rows")

    # margin_change
    margin_chg = tc.get_margin_change(prev_date2, prev_date)
    if margin_chg is not None and not margin_chg.empty:
        margin_chg = margin_chg[margin_chg["ts_code"].isin(candidate_pool)]
        result["margin_change"] = margin_chg
        print(f"[capital_flow] margin_change: {len(margin_chg)} rows")

    return result
