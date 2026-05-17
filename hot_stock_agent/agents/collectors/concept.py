"""Concept collector: bounded concept_detail + dc_concept + limit_list aggregation."""
from concurrent.futures import TimeoutError as FuturesTimeoutError

import pandas as pd

from ...config import settings
from ...utils.baostock_client import _run_with_timeout
from ...utils import tushare_client as tc


def collect(candidate_pool: list, trade_date: str) -> dict:
    """Collect concept data without letting per-stock calls block the pipeline."""
    return collect_for_refine_pool(candidate_pool, trade_date, include_detail=True)


def collect_light(trade_date: str) -> dict:
    return collect_for_refine_pool([], trade_date, include_detail=False)


def collect_for_refine_pool(candidate_pool: list, trade_date: str, include_detail: bool = True) -> dict:
    result = {"concept_detail": None, "dc_concept": None, "limit_list_d_all": None}

    detail_parts = []
    max_calls = getattr(settings, "CONCEPT_DETAIL_MAX_CALLS", 50)
    max_misses = getattr(settings, "CONCEPT_DETAIL_MAX_MISSES", 5)
    timeout_seconds = getattr(settings, "CONCEPT_DETAIL_TIMEOUT_SECONDS", 8.0)
    misses = 0
    attempted = 0

    if include_detail:
        for code in candidate_pool[:max_calls]:
            attempted += 1
            try:
                df = _run_with_timeout(tc.get_concept_detail_cached, timeout_seconds, code)
            except FuturesTimeoutError:
                print(f"[concept] concept_detail: {code} timeout after {timeout_seconds}s")
                df = None
            except Exception as exc:
                print(f"[concept] concept_detail: {code} failed: {str(exc)[:80]}")
                df = None

            if df is not None and not df.empty:
                detail_parts.append(df)
                misses = 0
                continue

            misses += 1
            if misses >= max_misses:
                print(f"[concept] concept_detail: stopped after {misses} consecutive misses")
                break

    if detail_parts:
        result["concept_detail"] = pd.concat(detail_parts, ignore_index=True)
        print(f"[concept] concept_detail: {len(result['concept_detail'])} rows ({attempted} calls)")
    elif include_detail:
        print(f"[concept] concept_detail: 0 rows ({attempted} calls)")

    df = tc.get_dc_concept_cached(trade_date)
    if df is not None and not df.empty:
        result["dc_concept"] = df
        print(f"[concept] dc_concept: {len(df)} rows")

    df = tc.get_limit_list_d_all(trade_date)
    if df is not None and not df.empty:
        result["limit_list_d_all"] = df
        print(f"[concept] limit_list_d_all: {len(df)} rows")

    return result
