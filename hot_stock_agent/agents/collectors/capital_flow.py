"""Capital flow: 同花顺北向(primary) + pywencai资金流 + margin (akshare backups).

hsgt_top10 已废弃 — 同花顺北向 262分钟级实时数据, 0.8s, 零鉴权。
"""
import time
from concurrent.futures import TimeoutError as FuturesTimeoutError

import pandas as pd
from ...utils import tushare_client as tc
from ...config import settings


BACKUP_FUND_FLOW_MAX = 3
BACKUP_FUND_FLOW_TIMEOUT = 8.0


def collect(candidate_pool: list, trade_date: str, prev_date: str, prev_date2: str, north_flow: dict | None = None) -> dict:
    result = {"moneyflow_dc": None, "moneyflow_dc_3d": None, "hsgt_top10": None, "margin_change": None}

    # 同花顺北向 (primary — 零鉴权 262分钟实时)
    north = north_flow
    if north is None:
        from ...utils.ths_client import get_north_flow
        north = get_north_flow()
    if north:
        result["north_flow"] = north  # raw dict for market context
        print("[capital_flow] north_flow: market-level only")

    # 主力资金流 (tushare → pywencai backup)
    df = tc.get_moneyflow_dc_no_retry(trade_date)
    if df is None or (hasattr(df, 'empty') and df.empty):
        from ...utils.akshare_client import get_stock_fund_flow
        from ...utils.baostock_client import _run_with_timeout
        parts = []
        backup_max = getattr(settings, "CAPITAL_FLOW_BACKUP_FUND_FLOW_MAX", BACKUP_FUND_FLOW_MAX)
        backup_timeout = getattr(settings, "CAPITAL_FLOW_BACKUP_FUND_FLOW_TIMEOUT", BACKUP_FUND_FLOW_TIMEOUT)
        backup_pool = candidate_pool[:backup_max]
        print(f"[capital_flow] moneyflow_dc unavailable, backup fund_flow top {len(backup_pool)}")
        for code in backup_pool:
            started = time.perf_counter()
            try:
                fdf = _run_with_timeout(get_stock_fund_flow, backup_timeout, code)
            except FuturesTimeoutError:
                print(f"[capital_flow] fund_flow {code} timeout after {backup_timeout:.0f}s")
                continue
            elapsed = time.perf_counter() - started
            print(f"[capital_flow] fund_flow {code} checked in {elapsed:.1f}s")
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
