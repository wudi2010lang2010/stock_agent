"""热度数据采集：ths_hot + dc_hot + limit_list_d"""
from ...utils import tushare_client as tc


def collect(candidate_pool: list, trade_date: str) -> dict:
    """采集热度数据"""
    result = {"ths_hot": None, "dc_hot": None, "limit_list": None}

    df = tc.get_ths_hot(trade_date)
    if df is not None and not df.empty:
        df = df[df["ts_code"].isin(candidate_pool)]
        result["ths_hot"] = df
        print(f"[popularity] ths_hot: {len(df)} 条")

    df = tc.get_dc_hot(trade_date)
    if df is not None and not df.empty:
        df = df[df["ts_code"].isin(candidate_pool)]
        result["dc_hot"] = df
        print(f"[popularity] dc_hot: {len(df)} 条")

    df = tc.get_limit_list_d_all(trade_date)
    if df is not None and not df.empty:
        df = df[df["ts_code"].isin(candidate_pool)]
        result["limit_list"] = df
        print(f"[popularity] limit_list: {len(df)} 条")

    return result
