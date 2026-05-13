"""
副驾驶对抗性研判：
- 维度冲突检测
- 分歧阿尔法特例识别
- 博弈状态标签判定
- 分时承接力计算
"""
import pandas as pd
import numpy as np
from datetime import datetime
from ...config import settings


def detect_conflicts(signals: dict, candidate_pool: list, popularity_data: dict,
                     capital_flow_data: dict, technical_data: dict, concept_data: dict,
                     trade_date: str = "") -> dict:
    """检测维度冲突和博弈状态，返回 {ts_code: {conflict_alerts, game_state, is_alpha, alpha_type}}"""
    conflict_results = {}

    limit_df = popularity_data.get("limit_list")
    limit_map = {}
    if limit_df is not None and not limit_df.empty:
        limit_map = limit_df.drop_duplicates(subset="ts_code").set_index("ts_code").to_dict("index")

    factor_df = technical_data.get("factor_pro")
    factor_map = {}
    if factor_df is not None and not factor_df.empty:
        factor_map = factor_df.set_index("ts_code").to_dict("index")

    db_df = technical_data.get("daily_basic")
    db_map = {}
    if db_df is not None and not db_df.empty:
        db_map = db_df.set_index("ts_code").to_dict("index")

    daily_df = technical_data.get("daily")
    daily_map = {}
    if daily_df is not None and not daily_df.empty:
        daily_map = daily_df.set_index("ts_code").to_dict("index")

    dc_concept_df = concept_data.get("dc_concept")

    for code in candidate_pool:
        if code not in signals:
            continue

        sig = signals[code]
        alerts = []

        # 人气升 + 趋势降
        rsi_raw = sig["raw"].get("rsi_6", 50)
        if rsi_raw > 75:
            alerts.append("🟡 情绪末端预警")

        # 缩量上涨
        pct_chg = float(daily_map.get(code, {}).get("pct_chg", 0))
        vr = sig["raw"].get("volume_ratio", 1)
        if pct_chg > 0 and vr < 0.7:
            alerts.append("🟡 筹码不稳-缩量")

        # 放量下跌
        if pct_chg < 0 and vr > 2:
            alerts.append("🔴 筹码松动")

        # 涨停 + 主力出货
        is_limit_up = sig["raw"].get("is_limit_up")
        net_mf_3d = sig["raw"].get("net_mf_3d", 0)
        if is_limit_up and net_mf_3d < 0:
            alerts.append("🔴 涨停出货")

        # 机构嘴炮
        broker_s = sig["raw"].get("broker_score", 0)
        net_rank = sig["raw"].get("net_mf_rank", 50)
        if broker_s > 60 and net_rank < 50:
            alerts.append("🟡 机构嘴炮")

        # 连板+高换手
        lt = int(limit_map.get(code, {}).get("limit_times", 0))
        turn = float(db_map.get(code, {}).get("turnover_rate", 0))
        if lt >= 3 and turn > 0.25:
            alerts.append("🔴 高位筹码博弈")

        # 人气高+板块跌
        ths_rank = sig["raw"].get("ths_rank", 100)
        if ths_rank <= 3 and dc_concept_df is not None and not dc_concept_df.empty:
            for _, cpt_row in dc_concept_df.iterrows():
                lead = str(cpt_row.get("lead_stock_code", ""))
                if lead == code:
                    pct = float(cpt_row.get("pct_change", 0))
                    if pct < 0:
                        alerts.append("🔴 情绪末端/无力回天")
                    break

        # 对倒嫌疑
        amount = float(daily_map.get(code, {}).get("amount", 0))
        net_amt_abs = abs(net_mf_3d)
        if vr > 3 and amount > 0 and (net_amt_abs / amount) < 0.01:
            alerts.append("🔴 疑似对倒/资金撤离")

        conflict_results[code] = {"conflict_alerts": alerts}

    # ── 博弈状态判定 ──
    for code in candidate_pool:
        if code not in signals or code not in conflict_results:
            continue

        sig = signals[code]
        pct_chg = float(daily_map.get(code, {}).get("pct_chg", 0))
        net_mf = sig["raw"].get("net_mf_3d", 0)
        close = sig["raw"].get("close", 0)
        high = sig["raw"].get("high", 0)
        low = sig["raw"].get("low", 0)
        open_p = sig["raw"].get("open", 0)
        vr = sig["raw"].get("volume_ratio", 1)
        ot = int(limit_map.get(code, {}).get("open_times", 0))
        is_limit_up = sig["raw"].get("is_limit_up")

        game_state = ""
        typical = (high + low + close) / 3 if (high > 0) else close

        if ot > 0 and is_limit_up:
            game_state = "🌟 分歧转一致"
        elif pct_chg > 0 and high > 0 and open_p > 0 and close < (high + open_p) / 2:
            game_state = "🔴 多头力竭"
        elif pct_chg > 0 and vr < 0.7:
            game_state = "🟡 缩量加速"
        elif pct_chg < 0 and net_mf > 0 and close > typical:
            game_state = "🟢 良性分歧"

        conflict_results[code]["game_state"] = game_state

    # ── 分歧阿尔法特例 ──
    from ...utils import tushare_client as tc
    actual_date = trade_date if trade_date else datetime.now().strftime("%Y%m%d")
    sh_idx_df = tc.get_index_daily("000001.SH", actual_date)
    sh_pct = 0
    if sh_idx_df is not None and not sh_idx_df.empty:
        sh_pct = float(sh_idx_df.iloc[0].get("pct_chg", 0))

    for code in candidate_pool:
        if code not in signals or code not in conflict_results:
            continue

        sig = signals[code]
        pct_chg = float(daily_map.get(code, {}).get("pct_chg", 0))
        net_mf = sig["raw"].get("net_mf_3d", 0)
        close = sig["raw"].get("close", 0)
        high = sig["raw"].get("high", 0)
        low = sig["raw"].get("low", 0)
        turn = float(db_map.get(code, {}).get("turnover_rate", 0))
        ma_250 = sig["raw"].get("ma_250", 0)
        typical = (high + low + close) / 3 if (high > 0) else close

        alpha_type = ""
        if sh_pct < -1 and pct_chg > 3:
            alpha_type = "A"
        elif net_mf < 0 and close > typical and turn > 0.20:
            alpha_type = "B"
        elif close > ma_250 > 0:
            alpha_type = "C"

        if alpha_type:
            conflict_results[code]["is_alpha"] = True
            conflict_results[code]["alpha_type"] = alpha_type

    return conflict_results


def calc_intraday_strength(mins_data: dict) -> dict:
    """计算分时承接力：close > 均价 的分钟占比"""
    results = {}
    for code, df in mins_data.items():
        if df is None or df.empty:
            continue
        try:
            total_amt = df["amount"].sum()
            total_vol = df["vol"].sum()
            avg_price = total_amt / total_vol if total_vol > 0 else 0
            above = (df["close"] > avg_price).sum()
            results[code] = above / len(df)
        except Exception:
            results[code] = 0.0
    return results
