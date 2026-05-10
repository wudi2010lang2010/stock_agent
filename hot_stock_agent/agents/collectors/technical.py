"""技术指标采集：stk_factor_pro（逐股）+ daily_basic + daily"""
import pandas as pd
from ...utils import tushare_client as tc


def collect(candidate_pool: list, trade_date: str) -> dict:
    """采集技术指标数据（不含九转，不含 cyq_perf）"""
    result = {"factor_pro": None, "daily_basic": None, "daily": None}

    df = tc.get_stk_factor_pro(candidate_pool, trade_date)
    if df is not None and not df.empty:
        result["factor_pro"] = df
        print(f"[technical] factor_pro: {len(df)} 条 (逐股 {len(candidate_pool)} 次调用)")

    df = tc.get_daily_basic_batch(trade_date, candidate_pool)
    if df is not None and not df.empty:
        result["daily_basic"] = df
        print(f"[technical] daily_basic: {len(df)} 条")

    df = tc.get_daily(trade_date, candidate_pool)
    if df is not None and not df.empty:
        result["daily"] = df
        print(f"[technical] daily: {len(df)} 条")

    return result
