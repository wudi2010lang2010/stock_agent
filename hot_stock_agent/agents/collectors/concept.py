"""题材概念采集：concept_detail + dc_concept + limit_list_d 聚合涨停数"""
import pandas as pd
from ...utils import tushare_client as tc


def collect(candidate_pool: list, trade_date: str) -> dict:
    """采集题材概念数据"""
    result = {"concept_detail": None, "dc_concept": None, "limit_list_d_all": None}

    # 概念明细（全量拉取后本地过滤）
    df = tc.get_concept_detail()
    if df is not None and not df.empty:
        df = df[df["ts_code"].isin(candidate_pool)]
        result["concept_detail"] = df
        print(f"[concept] concept_detail: {len(df)} 条 (全量拉取)")

    # 东方财富题材库
    df = tc.get_dc_concept(trade_date)
    if df is not None and not df.empty:
        result["dc_concept"] = df
        print(f"[concept] dc_concept: {len(df)} 条")

    # limit_list_d 全量（用于聚合板块涨停数）
    df = tc.get_limit_list_d_all(trade_date)
    if df is not None and not df.empty:
        result["limit_list_d_all"] = df
        print(f"[concept] limit_list_d_all: {len(df)} 条 (涨停聚合用)")

    return result
