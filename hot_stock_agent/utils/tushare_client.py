"""tushare pip 包封装，全局限流 + 错误处理 + 熔断"""
import os
import time
from datetime import datetime, timedelta
import pandas as pd
import tushare as ts
from dotenv import load_dotenv

try:
    from ..config import settings
except ImportError:
    from config import settings

load_dotenv()
_pro = None


def get_pro():
    """tushare pro_api 单例（顺序执行，无需线程安全）"""
    global _pro
    if _pro is None:
        token = os.environ.get("TUSHARE_TOKEN", "")
        if not token or token == "your_token_here":
            raise RuntimeError("TUSHARE_TOKEN 未设置，请在 .env 中配置")
        ts.set_token(token)
        _pro = ts.pro_api()
    return _pro


# ── 全局限流 ──────────────────────────────────────────
_last_call_time = 0.0
LONG_WAVE = 0.8   # Phase 1 实测：5/5 成功，0.6-0.8s/次


def safe_call(api_func, **kwargs):
    """全局限流 + 重试，单接口失败不影响其他接口"""
    global _last_call_time
    for attempt in range(2):
        now = time.time()
        elapsed = now - _last_call_time
        if elapsed < LONG_WAVE:
            time.sleep(LONG_WAVE - elapsed)
        try:
            result = api_func(**kwargs)
            if result is not None and (not hasattr(result, 'empty') or not result.empty):
                _last_call_time = time.time()
                return result
            if attempt < 1:
                time.sleep(5)
        except Exception as e:
            if attempt < 1:
                time.sleep(5)
            else:
                print(f"[tushare] 调用失败: {str(e)[:120]}")
    _last_call_time = time.time()
    return None


# ═══════════════════════════════════════════════════
# 热度
# ═══════════════════════════════════════════════════

def get_ths_hot(trade_date: str):
    """[DEPRECATED] 同花顺热榜。已被 ths_client.get_hot_stocks() 替代（同花顺热点接口, 0.45s, 含题材归因reason tags, 无限流）。保留用于backup。"""
    return safe_call(get_pro().ths_hot, trade_date=trade_date, market="A股市场", is_new="Y")


def get_dc_hot(trade_date: str):
    return safe_call(get_pro().dc_hot, trade_date=trade_date, market="A股市场", is_new="Y")


def get_dc_hot_no_retry(trade_date: str):
    try:
        return get_pro().dc_hot(trade_date=trade_date, market="A股市场", is_new="Y")
    except Exception as e:
        print(f"[tushare] dc_hot no-retry failed: {str(e)[:120]}")
        return None


def get_dc_hot_cached(trade_date: str):
    from .local_data_store import (
        POLICY_LOCAL_FIRST,
        POLICY_REMOTE_FIRST_STRICT,
        dc_hot_path,
        get_or_fetch_frame,
    )

    return get_or_fetch_frame(
        dc_hot_path(trade_date),
        lambda: get_dc_hot_no_retry(trade_date),
        {"dataset": "dc_hot", "trade_date": trade_date, "source": "tushare"},
        ttl_days=None,
        policy=POLICY_LOCAL_FIRST if _is_finalized_trade_date(trade_date) else POLICY_REMOTE_FIRST_STRICT,
    )


_limit_list_cache = None
_limit_list_cache_date = None
_limit_list_failure_date = None
_limit_list_failure_time = 0.0


def get_limit_list_d(trade_date: str):
    """涨跌停列表（含模块级缓存，limit_list_d 每分钟限 1 次，避免重复调用）"""
    global _limit_list_cache, _limit_list_cache_date, _limit_list_failure_date, _limit_list_failure_time
    if _limit_list_cache is not None and _limit_list_cache_date == trade_date:
        return _limit_list_cache
    if _limit_list_failure_date == trade_date:
        ttl = getattr(settings, "LIMIT_LIST_D_FAILURE_TTL_SECONDS", 70)
        if time.time() - _limit_list_failure_time < ttl:
            print(f"[tushare] limit_list_d fast-fail within {ttl}s: {trade_date}")
            return None
    result = safe_call(get_pro().limit_list_d, trade_date=trade_date, limit_type="U")
    if result is not None:
        _limit_list_cache = result
        _limit_list_cache_date = trade_date
        _limit_list_failure_date = None
        _limit_list_failure_time = 0.0
    else:
        _limit_list_failure_date = trade_date
        _limit_list_failure_time = time.time()
    return result


def get_limit_list_d_cached(trade_date: str):
    from .local_data_store import POLICY_LOCAL_FIRST, POLICY_REMOTE_FIRST_STRICT, get_or_fetch_frame, limit_list_path

    return get_or_fetch_frame(
        limit_list_path(trade_date),
        lambda: get_limit_list_d(trade_date),
        {"dataset": "limit_list_d", "trade_date": trade_date, "source": "tushare"},
        ttl_days=None,
        policy=POLICY_LOCAL_FIRST if _is_finalized_trade_date(trade_date) else POLICY_REMOTE_FIRST_STRICT,
    )


def get_limit_list_d_all(trade_date: str):
    """获取涨跌停数据，复用 get_limit_list_d 缓存"""
    return get_limit_list_d_cached(trade_date)


def get_limit_step(trade_date: str):
    """涨停连板天梯"""
    return safe_call(get_pro().limit_step, trade_date=trade_date)


# ═══════════════════════════════════════════════════
# 资金
# ═══════════════════════════════════════════════════

def get_moneyflow_dc(trade_date: str):
    return safe_call(get_pro().moneyflow_dc, trade_date=trade_date)


def get_moneyflow_dc_no_retry(trade_date: str):
    try:
        return get_pro().moneyflow_dc(trade_date=trade_date)
    except Exception as e:
        print(f"[tushare] moneyflow_dc no-retry failed: {str(e)[:120]}")
        return None


def get_hsgt_top10(trade_date: str):
    """[DEPRECATED] 北向十大成交。已被 ths_client.get_north_flow() 替代（同花顺北向, 262分钟实时, 0.8s, 零鉴权）。保留用于backup。"""
    return safe_call(get_pro().hsgt_top10, trade_date=trade_date)


def get_margin_detail(trade_date: str):
    return safe_call(get_pro().margin_detail, trade_date=trade_date)


def get_margin_change(trade_date: str, prev_date: str):
    """融资余额变化: T-1 vs T-2"""
    t1 = get_margin_detail(prev_date)
    t2 = get_margin_detail(trade_date)
    if t1 is None and t2 is None:
        return None
    if t1 is None:
        t2["rzye_chg"] = 0.0
        return t2[["ts_code", "rzye", "rzye_chg"]]
    if t2 is None:
        t1["rzye_chg"] = 0.0
        return t1[["ts_code", "rzye", "rzye_chg"]]
    t1 = t1.rename(columns={"rzye": "rzye_t1"})
    t2 = t2.rename(columns={"rzye": "rzye_t2"})
    merged = t1[["ts_code", "rzye_t1"]].merge(
        t2[["ts_code", "rzye_t2"]], on="ts_code", how="outer"
    )
    merged["rzye_chg"] = merged["rzye_t1"].fillna(0) - merged["rzye_t2"].fillna(0)
    merged["rzye"] = merged["rzye_t1"].fillna(merged["rzye_t2"]).fillna(0)
    return merged[["ts_code", "rzye", "rzye_chg"]]


# ═══════════════════════════════════════════════════
# 技术
# ═══════════════════════════════════════════════════

def get_stk_factor_pro(codes: list, trade_date: str) -> pd.DataFrame:
    """[DEPRECATED] 逐股调用 stk_factor_pro（batch 逗号分隔返回空数组，API 实测确认）。

    ⚠ 废弃原因（2026-05-11）：
    2000 分账户 stk_factor_pro 日限额 10 次，候选池 300+ 只需要 300+ 次，
    根本不可行。已由 baostock OHLCV + indicators.py 本地自算全面替代。
    保留此函数仅用于独立调试，pipeline 已不再调用。
    如需恢复此函数，必须先解决日限额问题（升级 tushare 积分或换数据源）。"""
    pro = get_pro()
    results = []
    for code in codes:
        df = safe_call(pro.stk_factor_pro,
                       ts_code=code, trade_date=trade_date,
                       fields="ts_code,macd_dif,macd_dea,macd,kdj_k,kdj_d,kdj_j,"
                              "rsi_6,rsi_12,volume_ratio,ma_bfq_250,close,open,high,low")
        if df is not None and not df.empty:
            results.append(df)
    return pd.concat(results, ignore_index=True) if results else None


def get_daily_basic_batch(trade_date: str, ts_codes: list = None):
    """全市场一次拉取，本地过滤"""
    df = get_daily_basic_cached(trade_date)
    if df is not None and ts_codes:
        df = df[df["ts_code"].isin(ts_codes)]
    return df


def get_daily(trade_date: str, ts_codes: list = None):
    """日线行情"""
    if ts_codes:
        code_str = ",".join(ts_codes)
        return safe_call(get_pro().daily, ts_code=code_str, trade_date=trade_date,
                         fields="ts_code,open,high,low,close,pre_close,pct_chg,vol,amount")
    return safe_call(get_pro().daily, trade_date=trade_date,
                     fields="ts_code,open,high,low,close,pre_close,pct_chg,vol,amount")


def get_index_daily(ts_code: str, trade_date: str):
    """指数日线"""
    return safe_call(get_pro().index_daily, ts_code=ts_code, trade_date=trade_date)


# ═══════════════════════════════════════════════════
# 分时（仅 09:35 用 1 次，5min 粒度，Top 20）
# ═══════════════════════════════════════════════════

def get_stk_mins_batch(ts_codes: list, trade_date: str) -> dict:
    """拉取分钟数据，5min 粒度。仅对 Top 20，每天限额 2 次。
    返回: {ts_code: DataFrame} 字典（与其他 get_* 返回 DataFrame 不同，调用方注意）"""
    results = {}
    for code in ts_codes:
        df = safe_call(get_pro().stk_mins,
                       ts_code=code, freq="5min",
                       start_date=f"{trade_date} 09:00:00",
                       end_date=f"{trade_date} 15:00:00")
        if df is not None:
            results[code] = df
    return results


# ═══════════════════════════════════════════════════
# 题材
# ═══════════════════════════════════════════════════

def get_concept_detail(ts_code: str):
    """获取单只股票的概念明细（concept_detail 要求必传 ts_code 或 id）"""
    return safe_call(get_pro().concept_detail, ts_code=ts_code, fields="ts_code,concept_name,id")


def get_concept_detail_no_retry(ts_code: str):
    try:
        return get_pro().concept_detail(ts_code=ts_code, fields="ts_code,concept_name,id")
    except Exception as e:
        print(f"[tushare] concept_detail no-retry failed {ts_code}: {str(e)[:120]}")
        return None


def get_concept_detail_cached(ts_code: str, ttl_days: int = 30):
    from .local_data_store import POLICY_TTL_CACHE, concept_detail_path, get_or_fetch_frame

    return get_or_fetch_frame(
        concept_detail_path(ts_code),
        lambda: get_concept_detail_no_retry(ts_code),
        {"dataset": "concept_detail", "ts_code": ts_code, "source": "tushare"},
        ttl_days=ttl_days,
        policy=POLICY_TTL_CACHE,
        cache_empty=True,
    )


def get_dc_concept(trade_date: str, idx_type: str = "概念板块"):
    return safe_call(get_pro().dc_concept, trade_date=trade_date, idx_type=idx_type)


def get_dc_concept_cached(trade_date: str, idx_type: str = "概念板块"):
    from .local_data_store import (
        POLICY_LOCAL_FIRST,
        POLICY_REMOTE_FIRST_STRICT,
        dc_concept_path,
        get_or_fetch_frame,
    )

    return get_or_fetch_frame(
        dc_concept_path(trade_date),
        lambda: get_dc_concept(trade_date, idx_type=idx_type),
        {"dataset": "dc_concept", "trade_date": trade_date, "source": "tushare"},
        ttl_days=None,
        policy=POLICY_LOCAL_FIRST if _is_finalized_trade_date(trade_date) else POLICY_REMOTE_FIRST_STRICT,
    )


# ═══════════════════════════════════════════════════
# 机构
# ═══════════════════════════════════════════════════

def get_broker_recommend(month: str):
    return safe_call(get_pro().broker_recommend, month=month)


def get_report_rc(ts_codes: list, trade_date: str):
    """个股研报，近30天。仅对前50只候选调用"""
    start = (datetime.strptime(trade_date, "%Y%m%d") - timedelta(days=30)).strftime("%Y%m%d")
    results = []
    for code in ts_codes:
        df = safe_call(get_pro().report_rc,
                       ts_code=code, start_date=start, end_date=trade_date)
        if df is not None:
            results.append(df)
    return pd.concat(results, ignore_index=True) if results else None


# ═══════════════════════════════════════════════════
# 其他
# ═══════════════════════════════════════════════════

def get_stock_basic():
    """全市场股票列表"""
    return safe_call(get_pro().stock_basic, list_status="L",
                     fields="ts_code,symbol,name,area,industry,market,list_date")


def get_stock_basic_cached(ttl_days: int = 30):
    from .local_data_store import POLICY_TTL_CACHE, get_or_fetch_frame, stock_basic_path

    return get_or_fetch_frame(
        stock_basic_path(),
        get_stock_basic,
        {"dataset": "stock_basic", "source": "tushare"},
        ttl_days=ttl_days,
        policy=POLICY_TTL_CACHE,
    )


def get_daily_info(trade_date: str):
    """沪深市场每日交易统计"""
    return safe_call(get_pro().daily_info, trade_date=trade_date)


def get_stock_st(trade_date: str):
    """ST 股票列表"""
    return safe_call(get_pro().stock_st, trade_date=trade_date)


def get_daily_basic(trade_date: str):
    """全市场 daily_basic"""
    return safe_call(get_pro().daily_basic, trade_date=trade_date)


def get_daily_basic_cached(trade_date: str):
    from .local_data_store import POLICY_LOCAL_FIRST, POLICY_REMOTE_FIRST_STRICT, daily_basic_path, get_or_fetch_frame

    return get_or_fetch_frame(
        daily_basic_path(trade_date),
        lambda: get_daily_basic(trade_date),
        {"dataset": "daily_basic", "trade_date": trade_date, "source": "tushare"},
        ttl_days=None,
        policy=POLICY_LOCAL_FIRST if _is_finalized_trade_date(trade_date) else POLICY_REMOTE_FIRST_STRICT,
    )


def _is_finalized_trade_date(trade_date: str) -> bool:
    """Whether a date snapshot should be treated as immutable enough for local-first reads."""
    today = datetime.now().strftime("%Y%m%d")
    if trade_date < today:
        return True
    if trade_date > today:
        return False
    return datetime.now().hour >= 16


def get_rt_k(ts_code: str):
    """实时日线行情，支持通配符 (如 '000858.SZ' 或 '000858.SZ,600519.SH')"""
    return safe_call(get_pro().rt_k, ts_code=ts_code)


def get_rt_idx_k(ts_code: str):
    """指数实时日线行情"""
    return safe_call(get_pro().rt_idx_k, ts_code=ts_code)
