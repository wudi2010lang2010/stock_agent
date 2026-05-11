"""Capital flow: 同花顺北向(primary) + pywencai资金流 + margin (akshare backups).

hsgt_top10 已废弃 — 同花顺北向 262分钟级实时数据, 0.8s, 零鉴权。
"""
import pandas as pd
from ...utils import tushare_client as tc


def collect(candidate_pool: list, trade_date: str, prev_date: str, prev_date2: str) -> dict:
    result = {"moneyflow_dc": None, "moneyflow_dc_3d": None, "hsgt_top10": None, "margin_change": None}

    # 同花顺北向 (primary — 零鉴权 262分钟实时)
    from ...utils.ths_client import get_north_flow
    north = get_north_flow()
    if north:
        result["north_flow"] = north  # raw dict for market context
        # For signal_processor compatibility: create simplified top10 from total
        result["hsgt_top10"] = pd.DataFrame([
            {"ts_code": "__TOTAL__", "net_amount": float(north.get("hgt", [0])[-1] or 0) + float(north.get("sgt", [0])[-1] or 0)}
        ])

    # 主力资金流 (tushare → pywencai backup)
    df = tc.get_moneyflow_dc(trade_date)
    if df is None or (hasattr(df, 'empty') and df.empty):
        from ...utils.akshare_client import get_stock_fund_flow
        parts = []
        for code in candidate_pool[:10]:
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

    # 融资余额
    margin_chg = tc.get_margin_change(prev_date2, prev_date)
    if margin_chg is not None and not margin_chg.empty:
        margin_chg = margin_chg[margin_chg["ts_code"].isin(candidate_pool)]
        result["margin_change"] = margin_chg
        print(f"[capital_flow] margin_change: {len(margin_chg)} rows")

    return result
