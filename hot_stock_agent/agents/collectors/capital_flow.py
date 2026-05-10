"""资金流向采集：moneyflow_dc + hsgt_top10 + margin 变动"""
import pandas as pd
from ...utils import tushare_client as tc


def collect(candidate_pool: list, trade_date: str, prev_date: str, prev_date2: str) -> dict:
    """采集资金流向数据。moneyflow_dc 每日限 2 次，仅拉当日。"""
    result = {"moneyflow_dc": None, "moneyflow_dc_3d": None, "hsgt_top10": None, "margin_change": None}

    # moneyflow_dc：仅当日（每日限额 2 次，无法做 3 日滚动）
    df = tc.get_moneyflow_dc(trade_date)
    if df is not None and not df.empty:
        df = df[df["ts_code"].isin(candidate_pool)]
        result["moneyflow_dc"] = df
        # 降级：用当日数据代替 3 日均值
        if "net_amount" in df.columns:
            mf_dup = df[["ts_code", "net_amount"]].copy()
            mf_dup["net_mf_3d"] = mf_dup["net_amount"]
            result["moneyflow_dc_3d"] = mf_dup
        print(f"[capital_flow] moneyflow_dc: {len(df)} 条")

    # 沪深港通 Top 10
    df = tc.get_hsgt_top10(trade_date)
    if df is not None and not df.empty:
        df = df[df["ts_code"].isin(candidate_pool)]
        result["hsgt_top10"] = df
        print(f"[capital_flow] hsgt_top10: {len(df)} 条")

    # 融资余额变动
    margin_chg = tc.get_margin_change(prev_date2, prev_date)
    if margin_chg is not None and not margin_chg.empty:
        margin_chg = margin_chg[margin_chg["ts_code"].isin(candidate_pool)]
        result["margin_change"] = margin_chg
        print(f"[capital_flow] margin_change: {len(margin_chg)} 条")

    return result
