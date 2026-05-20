"""全市场环境上下文采集：涨跌家数、成交额、连板梯度、最强板块"""
import pandas as pd
import numpy as np
from ...config import settings
from ...utils import tushare_client as tc
from ...models.state import MarketContext


def collect(candidate_pool: list, trade_date: str, north_flow: dict | None = None) -> MarketContext:
    """采集全市场环境数据，返回 MarketContext"""
    ctx = MarketContext(trade_date=trade_date)
    ctx.data_basis_date = trade_date

    try:
        north = north_flow
        if north is None:
            from ...utils.ths_client import get_north_flow
            north = get_north_flow()
        if north:
            hgt = float(north.get("hgt", [0])[-1] or 0)
            sgt = float(north.get("sgt", [0])[-1] or 0)
            ctx.north_flow_total = round(hgt + sgt, 2)
            ctx.north_flow_detail = f"沪股通 {hgt:.2f}亿 / 深股通 {sgt:.2f}亿"
    except Exception as e:
        print(f"[market_context] north_flow failed: {e}")

    try:
        dinfo = tc.get_daily_info(trade_date)
        if dinfo is not None and not dinfo.empty:
            ctx.daily_info_available = True
            ctx.total_amount = _market_amount_yi(dinfo)

            daily_all = tc.get_daily(trade_date)
            if daily_all is not None and not daily_all.empty and "pct_chg" in daily_all.columns:
                ctx.breadth_available = True
                ctx.up_count = int((daily_all["pct_chg"] > 0).sum())
                ctx.down_count = int((daily_all["pct_chg"] < 0).sum())
                total = ctx.up_count + ctx.down_count
                ctx.up_down_ratio = round(ctx.up_count / max(ctx.down_count, 1), 2) if total > 0 else 1.0
                ctx.advance_rate = round(ctx.up_count / total, 3) if total > 0 else 0.0
    except Exception as e:
        print(f"[market_context] 涨跌家数/成交额 获取失败: {e}")

    if not ctx.breadth_available:
        ctx.sentiment = "数据不足"
    elif ctx.up_down_ratio >= 2.0:
        ctx.sentiment = "强势"
    elif ctx.up_down_ratio >= 1.0:
        ctx.sentiment = "中性"
    else:
        ctx.sentiment = "弱势"

    # ── V3.17: SkillHub limit first (fast, reliable) ──
    _ths_astock_limit_fallback(ctx, trade_date)

    try:
        limit_all = tc.get_limit_list_d_all(trade_date) if not ctx.limit_stats_available else None
        if limit_all is not None and not limit_all.empty:
            ctx.limit_stats_available = True
            up_stocks = limit_all[limit_all["limit"] == "U"] if "limit" in limit_all.columns else limit_all
            if "limit" in limit_all.columns:
                ctx.limit_up_count = int((limit_all["limit"] == "U").sum())
                ctx.limit_down_count = int((limit_all["limit"] == "D").sum())
                ctx.blow_up_rate = round(
                    (len(limit_all) - ctx.limit_up_count) / max(len(limit_all), 1),
                    3,
                )
            else:
                ctx.limit_up_count = int(len(up_stocks))
            if "limit_times" in up_stocks.columns:
                ladder_counts = up_stocks["limit_times"].value_counts().sort_index()
                ctx.max_ladder = int(up_stocks["limit_times"].max()) if not up_stocks.empty else 0
                if ctx.max_ladder >= 3:
                    missing = False
                    for lv in range(ctx.max_ladder, 0, -1):
                        if lv not in ladder_counts.index:
                            missing = True
                            break
                    ctx.ladder_healthy = not missing
                else:
                    ctx.ladder_healthy = True
    except Exception as e:
        print(f"[market_context] 连板梯度 获取失败: {e}")

    # ── iwencai 实时板块排名（主数据源）──
    try:
        from ...utils.iwencai_client import get_top_sectors
        top_n = getattr(settings, "MARKET_CONTEXT_TOP_SECTOR_LIMIT", 3)
        top_sectors = get_top_sectors(top_n)[:top_n]
        if top_sectors:
            ctx.top_sector_name = top_sectors[0]["name"]
            ctx.top_sector_pct = top_sectors[0]["pct_change"]
            ctx.sector_available = True
            ts = [(s['name'], s['pct_change']) for s in top_sectors]
            print(f"[market_context] iwencai Top{top_n}: {ts}")
    except Exception as e:
        print(f"[market_context] iwencai failed: {e}")

    if not ctx.top_sector_name:
        try:
            dc_concept = tc.get_dc_concept_cached(trade_date)
            if dc_concept is not None and not dc_concept.empty:
                if "pct_change" in dc_concept.columns:
                    dc_concept["pct_change"] = pd.to_numeric(dc_concept["pct_change"], errors="coerce")
                    top = dc_concept.nlargest(1, "pct_change")
                    if not top.empty:
                        ctx.top_sector_name = str(top.iloc[0].get("name", ""))
                        ctx.top_sector_pct = float(top.iloc[0].get("pct_change", 0))
                        ctx.sector_available = True
        except Exception as e:
            print(f"[market_context] 最强板块 获取失败: {e}")

    ctx.high_position_feedback = _describe_high_position_feedback(ctx.max_ladder, ctx.ladder_healthy, ctx.blow_up_rate)
    if ctx.breadth_available or ctx.limit_stats_available:
        ctx.money_loss_effect = _describe_money_loss_effect(ctx.advance_rate, ctx.limit_down_count, ctx.up_down_ratio)
    else:
        ctx.money_loss_effect = "待确认"
    ctx.theme_persistence = _describe_theme_persistence(ctx.top_sector_name, ctx.top_sector_pct, ctx.sentiment)
    _finalize_quality(ctx)

    try:
        sh_idx = tc.get_index_daily("000001.SH", trade_date)
        if sh_idx is not None and not sh_idx.empty:
            pct = abs(float(sh_idx.iloc[0].get("pct_chg", 0)))
            if pct > 3:
                ctx.market_volatility_warning = True
                ctx.market_volatility_detail = f"上证波动 {pct:.1f}%，置信度降低"
    except Exception:
        pass

    print(f"[market_context] 环境: {ctx.sentiment}, 涨跌比={ctx.up_down_ratio}, "
          f"成交额={ctx.total_amount:.0f}亿, 最高板={ctx.max_ladder}, "
          f"强势板块={ctx.top_sector_name}({ctx.top_sector_pct:.1f}%)")

    return ctx


def _ths_astock_limit_fallback(ctx: MarketContext, trade_date: str) -> None:
    try:
        from ...adapters.ths_astock_adapter import ThsAstockAdapter
        adapter = ThsAstockAdapter()
        data = adapter.fetch_limit_up(trade_date)
        if isinstance(data, dict) and data.get("status") == "degraded":
            return
        if data and (isinstance(data, list) or hasattr(data, '__len__')):
            items = data if isinstance(data, list) else data.get("rows", [])
            if items:
                ctx.limit_stats_available = True
                ctx.limit_up_count = len(items)
                times = [s.get("limit_times", 1) for s in items if isinstance(s, dict)]
                ctx.max_ladder = max(times) if times else 0
                ctx.ladder_healthy = ctx.max_ladder >= 2
                print(f"[market_context] ths_astock limit fallback: {len(items)} limit-ups, max_ladder={ctx.max_ladder}")
    except Exception as e:
        print(f"[market_context] ths_astock limit fallback failed: {e}")


def _finalize_quality(ctx: MarketContext) -> None:
    warnings = []
    if not ctx.breadth_available:
        warnings.append("涨跌家数缺失")
    if not ctx.daily_info_available:
        warnings.append("成交额缺失")
    if not ctx.limit_stats_available:
        warnings.append("涨跌停与连板数据缺失")
    if not ctx.sector_available:
        warnings.append("主线板块缺失")
    ctx.market_context_warnings = warnings
    if ctx.breadth_available and ctx.daily_info_available and ctx.limit_stats_available:
        ctx.market_context_quality = "high"
    elif ctx.breadth_available or (ctx.daily_info_available and ctx.limit_stats_available):
        ctx.market_context_quality = "medium"
    else:
        ctx.market_context_quality = "low"


def _market_amount_yi(dinfo: pd.DataFrame) -> float:
    """Return two-market amount in Yi Yuan, avoiding duplicated category rows."""
    if dinfo is None or dinfo.empty or "amount" not in dinfo.columns:
        return 0.0
    if "ts_code" not in dinfo.columns:
        return round(float(pd.to_numeric(dinfo["amount"], errors="coerce").fillna(0).sum()), 2)

    by_code = dinfo.set_index("ts_code")["amount"]

    def amount_of(code: str) -> float:
        if code not in by_code.index:
            return 0.0
        value = pd.to_numeric(pd.Series([by_code.loc[code]]), errors="coerce").fillna(0).iloc[0]
        return float(value)

    preferred = amount_of("SH_A") + amount_of("SZ_MARKET")
    if preferred > 0:
        return round(preferred, 2)

    fallback = amount_of("SH_MARKET") + amount_of("SZ_MARKET")
    if fallback > 0:
        return round(fallback, 2)

    return round(float(pd.to_numeric(dinfo["amount"], errors="coerce").fillna(0).sum()), 2)


def _describe_high_position_feedback(max_ladder: int, ladder_healthy: bool, blow_up_rate: float) -> str:
    if max_ladder <= 0:
        return "高位反馈待确认"
    if blow_up_rate >= 0.35 or not ladder_healthy:
        return "高位分歧"
    if max_ladder >= 3:
        return "高位承接较强"
    return "高位温和"


def _describe_money_loss_effect(advance_rate: float, limit_down_count: int, up_down_ratio: float) -> str:
    if limit_down_count >= 10 or advance_rate < 0.35 or up_down_ratio < 0.7:
        return "强"
    if limit_down_count > 0 or advance_rate < 0.55 or up_down_ratio < 1.2:
        return "中"
    return "弱"


def _describe_theme_persistence(top_sector_name: str, top_sector_pct: float, sentiment: str) -> str:
    if not top_sector_name:
        return "题材持续性待确认"
    if top_sector_pct >= 3.0 and sentiment != "弱势":
        return f"{top_sector_name}领涨，题材有延续观察价值"
    if top_sector_pct > 0:
        return f"{top_sector_name}领涨，但持续性仍需盘中确认"
    return f"{top_sector_name}方向存在，强度不足"
