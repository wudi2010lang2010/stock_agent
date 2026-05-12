"""原始数据 → 标准化信号（0-100）"""
import pandas as pd
import numpy as np
from typing import Optional
from ...config import settings


def process_signals(
    popularity_data: dict,
    capital_flow_data: dict,
    technical_data: dict,
    concept_data: dict,
    institutional_data: dict,
    candidate_pool: list,
) -> dict:
    """
    将原始采集数据转换为标准化信号 (0-100)。
    返回 dict: {ts_code: {dimension: score, raw: {...}, risk_flags: [...]}}
    """
    scores = {code: {
        "popularity": 0.0, "capital_flow": 0.0, "technical": 0.0,
        "concept": 0.0, "institutional": 0.0,
        "risk_flags": [], "raw": {},
    } for code in candidate_pool}

    _score_popularity(scores, popularity_data)
    print(f"[signal_processor] 热度评分完成")

    _score_capital_flow(scores, capital_flow_data, candidate_pool)
    print(f"[signal_processor] 资金评分完成")

    _score_technical(scores, technical_data)
    print(f"[signal_processor] 技术评分完成")

    _score_concept(scores, concept_data, candidate_pool)
    print(f"[signal_processor] 题材评分完成")

    _score_institutional(scores, institutional_data)
    print(f"[signal_processor] 机构评分完成")

    _detect_risks(scores, technical_data, popularity_data, capital_flow_data)
    print(f"[signal_processor] 风险检测完成")

    return scores


def _score_popularity(scores: dict, data: dict):
    """热度维度评分"""
    ths = data.get("ths_hot")
    dc = data.get("dc_hot")
    limit = data.get("limit_list")

    if ths is not None and not ths.empty:
        for _, row in ths.iterrows():
            code = row["ts_code"]
            if code in scores:
                rank = float(row.get("rank", 50))
                scores[code]["raw"]["ths_rank"] = rank
                scores[code]["raw"]["ths_rank_score"] = max(0, 100 - rank * 1.5)

    if dc is not None and not dc.empty:
        for _, row in dc.iterrows():
            code = row["ts_code"]
            if code in scores:
                rank = float(row.get("rank", 50))
                scores[code]["raw"]["dc_rank"] = rank
                scores[code]["raw"]["dc_rank_score"] = max(0, 100 - rank * 1.5)

    if limit is not None and not limit.empty:
        for _, row in limit.iterrows():
            code = row["ts_code"]
            if code in scores:
                limit_val = str(row.get("limit", "")).upper()
                if limit_val == "U":
                    scores[code]["raw"]["limit_score"] = 100.0
                    scores[code]["raw"]["is_limit_up"] = True
                elif limit_val == "Z":
                    scores[code]["raw"]["limit_score"] = 30.0
                    scores[code]["raw"]["is_blow"] = True

    for code in scores:
        ths_s = scores[code]["raw"].get("ths_rank_score", 0)
        dc_s = scores[code]["raw"].get("dc_rank_score", 0)
        limit_s = scores[code]["raw"].get("limit_score", 0)

        cross = 0
        ths_rank = scores[code]["raw"].get("ths_rank", 100)
        dc_rank = scores[code]["raw"].get("dc_rank", 100)
        if ths_rank <= 20 and dc_rank <= 20:
            cross = 20

        base = (ths_s + dc_s) / 2 if (ths_s > 0 or dc_s > 0) else 0
        scores[code]["popularity"] = min(100, base + limit_s * 0.3 + cross)


def _score_capital_flow(scores: dict, data: dict, candidate_pool: list):
    """资金维度评分"""
    mf = data.get("moneyflow_dc_3d")
    hsgt = data.get("hsgt_top10")
    margin = data.get("margin_change")

    if mf is not None and not mf.empty and "net_mf_3d" in mf.columns:
        net_vals = mf.set_index("ts_code")["net_mf_3d"]
        all_vals = net_vals.values
        for code in candidate_pool:
            if code in net_vals.index:
                val = net_vals[code]
                scores[code]["raw"]["net_mf_3d"] = val
                scores[code]["raw"]["net_mf_rank"] = (all_vals < val).mean() * 100

    if hsgt is not None and not hsgt.empty:
        if "net_amount" in hsgt.columns:
            all_net = hsgt["net_amount"].values
            for _, row in hsgt.iterrows():
                code = row["ts_code"]
                if code in scores:
                    net_amt = float(row.get("net_amount") or 0)
                    scores[code]["raw"]["north_net_amount"] = net_amt
                    scores[code]["raw"]["north_net_rank"] = (all_net < net_amt).mean() * 100 if len(all_net) > 0 else 0

    if margin is not None and not margin.empty:
        chg_vals = margin.set_index("ts_code")["rzye_chg"]
        all_chg = chg_vals.values
        for code in candidate_pool:
            if code in chg_vals.index:
                val = chg_vals[code]
                scores[code]["raw"]["margin_chg"] = val
                scores[code]["raw"]["margin_chg_rank"] = (all_chg < val).mean() * 100

    for code in scores:
        inflow = scores[code]["raw"].get("net_mf_rank", 0)
        north = scores[code]["raw"].get("north_net_rank", 0)
        margin_r = scores[code]["raw"].get("margin_chg_rank", 0)

        north_amt = scores[code]["raw"].get("north_net_amount", 0)
        margin_chg = scores[code]["raw"].get("margin_chg", 0)
        resonance = 10 if (north_amt > 0 and margin_chg > 0) else 0

        scores[code]["capital_flow"] = min(100, 0.5 * inflow + 0.3 * north + 0.2 * margin_r + resonance)


def _score_technical(scores: dict, data: dict):
    """技术维度评分（不含九转）"""
    factor = data.get("factor_pro")
    db = data.get("daily_basic")

    if factor is not None and not factor.empty:
        factor = factor.set_index("ts_code")
        for code in scores:
            if code not in factor.index:
                continue
            row = factor.loc[code]

            dif = float(row.get("macd_dif", 0))
            dea = float(row.get("macd_dea", 0))
            macd_val = float(row.get("macd", 0))
            if dif > dea and macd_val > 0:
                scores[code]["raw"]["macd_score"] = 80
            elif dif > dea and macd_val <= 0:
                scores[code]["raw"]["macd_score"] = 60
            else:
                scores[code]["raw"]["macd_score"] = 30

            j = float(row.get("kdj_j", 50))
            if 50 < j < 80:
                scores[code]["raw"]["kdj_score"] = 90
            elif j >= 80:
                scores[code]["raw"]["kdj_score"] = 70
            elif j < 50:
                scores[code]["raw"]["kdj_score"] = 40
            else:
                scores[code]["raw"]["kdj_score"] = 50

            rsi = float(row.get("rsi_6", 50))
            if 50 <= rsi <= 70:
                scores[code]["raw"]["rsi_score"] = 100
            elif 70 < rsi <= 80:
                scores[code]["raw"]["rsi_score"] = 70
            elif rsi > 80:
                scores[code]["raw"]["rsi_score"] = 40
            else:
                scores[code]["raw"]["rsi_score"] = 50

            vr = float(row.get("volume_ratio", 1))
            if vr > 3:
                scores[code]["raw"]["vol_ratio_score"] = 100
            elif vr > 2:
                scores[code]["raw"]["vol_ratio_score"] = 80
            elif vr > 1:
                scores[code]["raw"]["vol_ratio_score"] = 60
            else:
                scores[code]["raw"]["vol_ratio_score"] = 30

            scores[code]["raw"]["rsi_6"] = rsi
            scores[code]["raw"]["volume_ratio"] = vr
            scores[code]["raw"]["kdj_j"] = j
            scores[code]["raw"]["close"] = float(row.get("close", 0))
            scores[code]["raw"]["open"] = float(row.get("open", 0))
            scores[code]["raw"]["high"] = float(row.get("high", 0))
            scores[code]["raw"]["low"] = float(row.get("low", 0))
            scores[code]["raw"]["ma_250"] = float(row.get("ma_bfq_250", 0))

    # 技术综合分 (v2 spec: 0.30*MACD + 0.20*KDJ + 0.20*RSI + 0.30*volume_ratio)
    for code in scores:
        macd_s = scores[code]["raw"].get("macd_score", 30)
        kdj_s = scores[code]["raw"].get("kdj_score", 50)
        rsi_s = scores[code]["raw"].get("rsi_score", 50)
        vr_s = scores[code]["raw"].get("vol_ratio_score", 30)

        scores[code]["technical"] = 0.30 * macd_s + 0.20 * kdj_s + 0.20 * rsi_s + 0.30 * vr_s


def _score_concept(scores: dict, data: dict, candidate_pool: list):
    """题材维度评分（v2 spec: dc_concept.strength + limit_list_d 聚合 + concept_detail）"""
    concept_detail = data.get("concept_detail")
    dc_concept = data.get("dc_concept")
    limit_all = data.get("limit_list_d_all")

    # 1. 板块涨停数：从 limit_list_d_all 按概念聚合涨停数
    concept_zt_counts = {}
    if limit_all is not None and not limit_all.empty:
        limit_up = limit_all[limit_all["limit"] == "U"] if "limit" in limit_all.columns else limit_all
        limit_codes = set(limit_up["ts_code"].tolist()) if not limit_up.empty else set()

        if concept_detail is not None and not concept_detail.empty:
            for _, row in concept_detail.iterrows():
                code = row["ts_code"]
                cpt_name = row.get("concept_name", "")
                if code in limit_codes:
                    concept_zt_counts[cpt_name] = concept_zt_counts.get(cpt_name, 0) + 1

    # 2. 概念覆盖数（百分位排名）
    concept_counts_by_code = {}
    if concept_detail is not None and not concept_detail.empty:
        concept_counts = concept_detail.groupby("ts_code").size()
        all_counts = concept_counts.values
        for code in candidate_pool:
            if code in concept_counts.index:
                count = concept_counts[code]
                concept_counts_by_code[code] = count
                scores[code]["raw"]["concept_count"] = count
                scores[code]["raw"]["concept_coverage"] = (all_counts < count).mean() * 100

    # 3. dc_concept: strength & lead_stock & 板块涨幅
    if dc_concept is not None and not dc_concept.empty:
        all_strength = pd.to_numeric(dc_concept["strength"], errors="coerce").dropna().values if "strength" in dc_concept.columns else []
        for _, row in dc_concept.iterrows():
            cpt_name = str(row.get("name", ""))
            lead_code = str(row.get("lead_stock_code", ""))
            strength_val = float(row.get("strength", 0))

            if lead_code in scores:
                scores[lead_code]["raw"]["is_sector_leader"] = True
                scores[lead_code]["raw"]["sector_name"] = cpt_name
                scores[lead_code]["raw"]["sector_strength"] = strength_val
                if len(all_strength) > 0:
                    scores[lead_code]["raw"]["strength_rank"] = (all_strength < strength_val).mean() * 100

    # 4. 题材综合分
    all_zt = list(concept_zt_counts.values()) if concept_zt_counts else [0]
    for code in scores:
        zt_count = 0
        if concept_detail is not None and not concept_detail.empty:
            code_concepts = concept_detail[concept_detail["ts_code"] == code]["concept_name"].tolist()
            zt_count = max([concept_zt_counts.get(c, 0) for c in code_concepts], default=0)
        zt_num_s = (sum(1 for v in all_zt if v < zt_count) / max(len(all_zt), 1)) * 100

        leader_s = 100 if scores[code]["raw"].get("is_sector_leader") else 0
        strength_s = scores[code]["raw"].get("strength_rank", 50)
        coverage_s = scores[code]["raw"].get("concept_coverage", 0)

        scores[code]["concept"] = 0.25 * zt_num_s + 0.30 * leader_s + 0.20 * strength_s + 0.25 * coverage_s


def _score_institutional(scores: dict, data: dict):
    """机构维度评分"""
    broker = data.get("broker_recommend")
    report = data.get("report_rc")

    if broker is not None and not broker.empty:
        broker_counts = broker.groupby("ts_code").size()
        for code in scores:
            if code in broker_counts.index:
                cnt = broker_counts[code]
                scores[code]["raw"]["broker_rec_count"] = cnt
                scores[code]["raw"]["broker_score"] = min(100, cnt * 20)

    if report is not None and not report.empty:
        report_counts = report.groupby("ts_code").size()
        for code in scores:
            if code in report_counts.index:
                cnt = report_counts[code]
                scores[code]["raw"]["report_count"] = cnt
                scores[code]["raw"]["report_score"] = min(100, cnt * 15)

    for code in scores:
        broker_s = scores[code]["raw"].get("broker_score", 0)
        report_s = scores[code]["raw"].get("report_score", 0)
        scores[code]["institutional"] = 0.5 * broker_s + 0.5 * report_s


def _detect_risks(scores: dict, technical_data: dict, popularity_data: dict, capital_flow_data: dict):
    """检测风险信号（v2 spec: 5 种风险，不含九转）"""
    factor = technical_data.get("factor_pro")
    limit_list = popularity_data.get("limit_list")
    db = technical_data.get("daily_basic")
    mf = capital_flow_data.get("moneyflow_dc")

    factor_map = {}
    if factor is not None and not factor.empty:
        factor_map = factor.set_index("ts_code").to_dict("index")

    limit_map = {}
    if limit_list is not None and not limit_list.empty:
        # Deduplicate — akshare lhb_detail may have multiple entries per stock
        limit_dedup = limit_list.drop_duplicates(subset='ts_code', keep='first')
        limit_map = limit_dedup.set_index("ts_code").to_dict("index")

    db_map = {}
    if db is not None and not db.empty:
        db_map = db.set_index("ts_code").to_dict("index")

    mf_map = {}
    if mf is not None and not mf.empty:
        mf_map = mf.set_index("ts_code").to_dict("index")

    for code in scores:
        flags = []

        # 连板过热
        if code in limit_map:
            lt = int(limit_map[code].get("limit_times", 0))
            if lt >= settings.RISK_LADDER_OVERHEAT:
                flags.append("连板过热")

        # 高位超买
        rsi = scores[code]["raw"].get("rsi_6", 50)
        if rsi > settings.RISK_RSI_OVERBOUGHT:
            flags.append("高位超买")

        # 换手异常
        turn = float(db_map.get(code, {}).get("turnover_rate", 0))
        if turn > settings.RISK_TURNOVER_ABNORMAL:
            flags.append("换手异常")

        # 炸板风险
        if code in limit_map:
            ot = int(limit_map[code].get("open_times", 0))
            if ot >= settings.RISK_OPEN_TIMES:
                flags.append("炸板风险")

        # 资金背离：涨停 + 主力净流出
        is_limit_up = scores[code]["raw"].get("is_limit_up")
        net_mf = scores[code]["raw"].get("net_mf_3d", 0)
        if is_limit_up and net_mf < 0:
            flags.append("资金背离")

            scores[code]["risk_flags"] = flags

    # ── 事件风险检测 (iwencai event-query) ──
    _detect_event_risks(scores)


def _detect_event_risks(scores: dict):
    """事件风险: 解禁/业绩预警/大股东质押 (iwencai hithink-event-query)"""
    try:
        from ...utils.iwencai_client import query_sectors
        import requests, secrets, json

        # Only query top 20 to stay within API limits (100/day)
        top_codes = sorted(
            [(c, sum([scores[c].get('popularity', 0), scores[c].get('capital_flow', 0),
                      scores[c].get('technical', 0), scores[c].get('concept', 0)]))
             for c in scores],
            key=lambda x: x[1], reverse=True
        )[:20]
        top_codes = [c for c, _ in top_codes]

        from ...config import settings
        BASE = settings.IWENCAI_BASE
        KEY = settings.IWENCAI_KEY

        if not KEY:
            return

        headers = {
            "Authorization": f"Bearer {KEY}",
            "Content-Type": "application/json",
            "X-Claw-Call-Type": "normal",
            "X-Claw-Skill-Id": "hithink-event-query",
            "X-Claw-Skill-Version": "2.0.0",
            "X-Claw-Plugin-Id": "none",
            "X-Claw-Plugin-Version": "none",
            "X-Claw-Trace-Id": secrets.token_hex(32),
        }

        event_count = 0
        for code in top_codes[:5]:  # Limit to 5 queries (each queries multiple events per stock)
            try:
                r = requests.post(
                    f"{BASE}/v1/query2data",
                    json={"query": f"{code} 近期解禁 业绩预告 质押", "page": "1", "limit": "5"},
                    headers=headers, timeout=10,
                )
                if r.status_code != 200:
                    continue
                datas = r.json().get("datas", [])
                if not datas or code not in scores:
                    continue

                # Scan events for risk keywords
                for item in datas:
                    event_text = json.dumps(item, ensure_ascii=False).lower()
                    if '解禁' in event_text and code in scores:
                        scores[code]["risk_flags"].append("即将解禁")
                        scores[code]["risk_level"] = "高"
                        event_count += 1
                    if ('预警' in event_text or '预降' in event_text or '亏损' in event_text) and code in scores:
                        scores[code]["risk_flags"].append("业绩预警")
                        event_count += 1
                    if '质押' in event_text and code in scores:
                        # Check if pledge ratio > 60
                        pledge_text = str(item)
                        scores[code]["risk_flags"].append("大股东质押")
                        event_count += 1

            except Exception:
                continue

        if event_count > 0:
            print(f"[signal_processor] event risks: {event_count} flags added (iwencai)")
    except Exception as e:
        print(f"[signal_processor] event risk detection failed: {e}")

    # ── 事件风险检测 (iwencai) ──
    _detect_event_risks(scores)
