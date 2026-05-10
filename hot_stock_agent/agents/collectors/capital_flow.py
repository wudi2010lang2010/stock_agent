"""资金流向采集：moneyflow_dc + hsgt_top10 + margin 变动"""
import pandas as pd
from ...utils import tushare_client as tc


def collect(candidate_pool: list, trade_date: str, prev_date: str, prev_date2: str) -> dict:
    """采集资金流向数据"""
    result = {"moneyflow_dc": None, "moneyflow_dc_3d": None, "hsgt_top10": None, "margin_change": None}

    df = tc.get_moneyflow_dc(trade_date)
    if df is not None and not df.empty:
        df = df[df["ts_code"].isin(candidate_pool)]
        result["moneyflow_dc"] = df
        print(f"[capital_flow] moneyflow_dc: {len(df)} 条")

    # 近 3 日净流入（过滤一日游）
    mf_parts = []
    for offset in [0, 1, 2]:
        from ...utils.date_utils import get_prev_trade_date
        try:
            dt = get_prev_trade_date(trade_date, offset)
            mf = tc.get_moneyflow_dc(dt)
            if mf is not None and not mf.empty:
                mf = mf[["ts_code", "net_amount"]].copy()
                mf = mf.rename(columns={"net_amount": f"net_d{offset}"})
                mf_parts.append(mf)
        except Exception:
            pass
    if mf_parts:
        mf_3d = mf_parts[0]
        for part in mf_parts[1:]:
            mf_3d = mf_3d.merge(part, on="ts_code", how="outer")
        mf_3d = mf_3d.fillna(0)
        mf_3d["net_mf_3d"] = mf_3d[[c for c in mf_3d.columns if c.startswith("net_d")]].mean(axis=1)
        mf_3d = mf_3d[mf_3d["ts_code"].isin(candidate_pool)]
        result["moneyflow_dc_3d"] = mf_3d
        print(f"[capital_flow] moneyflow_3d: {len(mf_3d)} 条")

    df = tc.get_hsgt_top10(trade_date)
    if df is not None and not df.empty:
        df = df[df["ts_code"].isin(candidate_pool)]
        result["hsgt_top10"] = df
        print(f"[capital_flow] hsgt_top10: {len(df)} 条")

    margin_chg = tc.get_margin_change(prev_date2, prev_date)
    if margin_chg is not None and not margin_chg.empty:
        margin_chg = margin_chg[margin_chg["ts_code"].isin(candidate_pool)]
        result["margin_change"] = margin_chg
        print(f"[capital_flow] margin_change: {len(margin_chg)} 条")

    return result
