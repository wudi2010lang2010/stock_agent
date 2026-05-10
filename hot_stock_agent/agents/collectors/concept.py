"""题材概念采集：concept_detail（逐股）+ dc_concept + limit_list_d 聚合涨停数"""
import pandas as pd
from ...utils import tushare_client as tc


def collect(candidate_pool: list, trade_date: str) -> dict:
    """采集题材概念数据"""
    result = {"concept_detail": None, "dc_concept": None, "limit_list_d_all": None}

    # 概念明细（逐股调用，concept_detail 要求必传 ts_code）
    detail_parts = []
    for code in candidate_pool:
        df = tc.get_concept_detail(code)
        if df is not None and not df.empty:
            detail_parts.append(df)
    if detail_parts:
        result["concept_detail"] = pd.concat(detail_parts, ignore_index=True)
        print(f"[concept] concept_detail: {len(result['concept_detail'])} 条 (逐股 {len(candidate_pool)} 次调用)")

    # 东方财富题材库
    df = tc.get_dc_concept(trade_date)
    if df is not None and not df.empty:
        result["dc_concept"] = df
        print(f"[concept] dc_concept: {len(df)} 条")

    # limit_list_d（复用缓存，用于聚合板块涨停数）
    df = tc.get_limit_list_d_all(trade_date)
    if df is not None and not df.empty:
        result["limit_list_d_all"] = df
        print(f"[concept] limit_list_d_all: {len(df)} 条 (涨停聚合用)")

    return result
