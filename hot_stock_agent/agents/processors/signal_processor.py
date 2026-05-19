"""原始数据 → 标准化信号（0-100）"""
import pandas as pd
import numpy as np
from typing import Optional
from ...config import settings
from ...trading.turnover_risk import classify_turnover_risk


CRITICAL_RISK_FLAGS = {"连板过热", "即将解禁", "业绩预警"}


def calculate_risk_level(flags: list) -> str:
    """Map deterministic risk flags to low/medium/high risk level."""
    unique_flags = set(flags or [])
    if unique_flags & CRITICAL_RISK_FLAGS:
        return "高"
    if len(unique_flags) >= 3:
        return "高"
    if len(unique_flags) == 2:
        return "中"
    return "低"


def process_signals(
    popularity_data: dict,
    capital_flow_data: dict,
    technical_data: dict,
    concept_data: dict,
    institutional_data: dict,
    candidate_pool: list,
    overnight_context: dict = None,
) -> dict:
    """
    将原始采集数据转换为标准化信号 (0-100)。
    返回 dict: {ts_code: {dimension: score, raw: {...}, risk_flags: [...]}}
    """
    scores = {code: {
        "popularity": 0.0, "capital_flow": 0.0, "technical": 0.0,
        "concept": 0.0, "institutional": 0.0,
        "risk_flags": [], "raw": {},
        "data_quality": {
            "popularity": "missing",
            "capital_flow": "missing",
            "technical": "missing",
            "concept": "missing",
            "institutional": "missing",
        },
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

    apply_context_scores(scores, overnight_context)
    print("[signal_processor] premarket context scoring done")

    _detect_risks(scores, technical_data, popularity_data, capital_flow_data)
    print(f"[signal_processor] 风险检测完成")

    return scores


def apply_context_scores(scores: dict, overnight_context: dict = None):
    context = overnight_context or {}
    tide = context.get("capital_tide", {})
    tide_phase = tide.get("phase", "")
    themes = context.get("themes", [])
    for theme in themes:
        related = theme.get("related_stocks", [])
        strength = float(theme.get("strength", 0) or 0)
        continuation = float(theme.get("continuation", 0) or 0)
        crowding = float(theme.get("crowding_risk", 0) or 0)
        retreat = float(theme.get("retreat_risk", 0) or 0)
        for code in related:
            if code not in scores:
                continue
            raw = scores[code].setdefault("raw", {})
            raw["news_catalyst_score"] = max(raw.get("news_catalyst_score", 0), round(strength * 100, 1))
            raw["sector_continuation_score"] = max(raw.get("sector_continuation_score", 0), round(continuation * 100, 1))
            raw["theme_crowding_penalty"] = max(raw.get("theme_crowding_penalty", 0), round(crowding * 30, 1))
            raw["retreat_penalty"] = max(raw.get("retreat_penalty", 0), round(retreat * 30, 1))
            raw["context_theme_name"] = theme.get("theme_name", "")
            raw["context_theme_reason"] = theme.get("reason", "")
            scores[code].setdefault("data_quality", {})["overnight_context"] = "available"
            flags = scores[code].setdefault("risk_flags", [])
            if crowding >= 0.75 and "题材拥挤" not in flags:
                flags.append("题材拥挤")
            if retreat >= 0.75 and "题材退潮" not in flags:
                flags.append("题材退潮")
    _apply_tide_scores(scores, tide_phase)
    _apply_stock_news_risks(scores, context.get("stock_news_risks", {}))


def _apply_tide_scores(scores: dict, tide_phase: str):
    for code, item in scores.items():
        raw = item.setdefault("raw", {})
        flags = item.setdefault("risk_flags", [])
        is_limit_up = bool(raw.get("is_limit_up"))
        ths_rank = float(raw.get("ths_rank", 999) or 999)
        volume_ratio = float(raw.get("volume_ratio", 0) or 0)

        tide_score = 0.0
        mismatch = 0.0
        if tide_phase == "涨潮":
            tide_score = 8.0 if is_limit_up or ths_rank <= 20 else 3.0
        elif tide_phase == "回流":
            tide_score = 6.0 if ths_rank <= 20 else 0.0
            mismatch = 4.0 if ths_rank > 50 and volume_ratio > 2 else 0.0
        elif tide_phase == "高潮":
            tide_score = 3.0 if ths_rank <= 10 else 0.0
            mismatch = 6.0 if volume_ratio > 2 and not is_limit_up else 2.0
        elif tide_phase == "退潮":
            mismatch = 8.0 if volume_ratio > 2 or ths_rank <= 20 else 4.0
        elif tide_phase == "冰点":
            mismatch = 5.0 if volume_ratio > 2 else 2.0

        raw["capital_tide_score"] = tide_score
        raw["tide_mismatch_penalty"] = mismatch
        if mismatch >= 6 and "资金潮汐不匹配" not in flags:
            flags.append("资金潮汐不匹配")


def _apply_stock_news_risks(scores: dict, stock_news_risks: dict):
    for code, risks in (stock_news_risks or {}).items():
        if code not in scores:
            continue
        raw = scores[code].setdefault("raw", {})
        flags = scores[code].setdefault("risk_flags", [])
        labels = []
        for item in risks:
            label = item.get("risk", "")
            if label and label not in labels:
                labels.append(label)
            if label and label not in flags:
                flags.append(label)
        raw["stock_news_risks"] = risks
        raw["event_risk_penalty"] = min(10.0, len(labels) * 4.0)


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
                reason = str(row.get("reason", "") or "").strip()
                if reason:
                    tags = [
                        item.strip()
                        for item in reason.replace("，", "+").replace("、", "+").split("+")
                        if item.strip()
                    ]
                    scores[code]["raw"]["ths_reason"] = reason
                    scores[code]["raw"]["ths_reason_tags"] = tags[:8]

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
        if any(k in scores[code]["raw"] for k in ("ths_rank", "dc_rank", "limit_score")):
            scores[code]["data_quality"]["popularity"] = "available"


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
        if any(k in scores[code]["raw"] for k in ("net_mf_rank", "north_net_rank", "margin_chg_rank")):
            scores[code]["data_quality"]["capital_flow"] = "available"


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
        if any(k in scores[code]["raw"] for k in ("macd_score", "kdj_score", "rsi_score", "vol_ratio_score")):
            scores[code]["data_quality"]["technical"] = "available"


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
        if any(k in scores[code]["raw"] for k in ("concept_count", "sector_strength", "concept_coverage")):
            scores[code]["data_quality"]["concept"] = "available"
        tags = scores[code]["raw"].get("ths_reason_tags", [])
        if tags and not scores[code]["raw"].get("concept_count"):
            reason_score = min(35.0, 12.0 + 4.0 * len(tags))
            scores[code]["raw"]["concept_reason_score"] = reason_score
            scores[code]["concept"] = max(scores[code]["concept"], reason_score)
            scores[code]["data_quality"]["concept"] = "reason_only"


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
        if any(k in scores[code]["raw"] for k in ("broker_score", "report_score")):
            scores[code]["data_quality"]["institutional"] = "available"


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

        # 换手风险细分：只替换标签表达，不修改评分权重和排序。
        turn = float(db_map.get(code, {}).get("turnover_rate", 0))
        if turn > settings.RISK_TURNOVER_ABNORMAL:
            raw = scores[code].get("raw", {})
            daily_row = db_map.get(code, {})
            flags.append(
                classify_turnover_risk(
                    turnover_rate=turn,
                    pct_chg=raw.get("pct_chg", daily_row.get("pct_chg", 0)),
                    close=raw.get("close", daily_row.get("close", 0)),
                    open=raw.get("open", daily_row.get("open", 0)),
                    high=raw.get("high", daily_row.get("high", 0)),
                    low=raw.get("low", daily_row.get("low", 0)),
                    volume_ratio=raw.get("volume_ratio", daily_row.get("volume_ratio", 0)),
                )
            )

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

    for code in scores:
        scores[code]["risk_flags"] = list(dict.fromkeys(scores[code].get("risk_flags", [])))
        scores[code]["risk_level"] = calculate_risk_level(scores[code]["risk_flags"])


_event_risk_cache = {}

def _detect_event_risks(scores: dict):
    """事件风险: 解禁/业绩预警/大股东质押 (iwencai hithink-event-query).
    使用候选集合缓存，避免同一轮 pipeline 重复请求但不丢失最终输出。"""
    cache_key = tuple(sorted(scores.keys())[:10])
    if cache_key in _event_risk_cache:
        for code, flags in _event_risk_cache[cache_key].items():
            if code in scores:
                scores[code].setdefault("risk_flags", []).extend(flags)
        return

    detected = {}
    try:
        import requests, secrets, json
        from ...config import settings
        BASE = settings.IWENCAI_BASE
        KEY = settings.IWENCAI_KEY
        if not KEY:
            _event_risk_cache[cache_key] = detected
            return

        # Only check top 5 stocks (each API call = 1 request, 5 total)
        sorted_codes = sorted(scores.keys(),
            key=lambda c: scores[c].get('popularity', 0) + scores[c].get('capital_flow', 0)
                        + scores[c].get('technical', 0) + scores[c].get('concept', 0),
            reverse=True)

        for code in sorted_codes[:3]:
            flags = []
            try:
                r = requests.post(f"{BASE}/v1/query2data",
                    json={"query": f"{code} 近期 解禁 质押 业绩预警", "page": "1", "limit": "3"},
                    headers={
                        "Authorization": f"Bearer {KEY}",
                        "Content-Type": "application/json",
                        "X-Claw-Call-Type": "normal",
                        "X-Claw-Skill-Id": "hithink-event-query",
                        "X-Claw-Skill-Version": "2.0.0",
                        "X-Claw-Plugin-Id": "none",
                        "X-Claw-Plugin-Version": "none",
                        "X-Claw-Trace-Id": secrets.token_hex(32),
                    }, timeout=3)
                if r.status_code != 200:
                    continue
                datas = r.json().get("datas", [])
                event_text = json.dumps(datas, ensure_ascii=False)

                if '解禁' in event_text:
                    flags.append("即将解禁")
                if '预警' in event_text or '预降' in event_text:
                    flags.append("业绩预警")
                if '质押' in event_text:
                    flags.append("大股东质押")
            except Exception:
                continue
            if flags:
                detected[code] = flags
                if code in scores:
                    scores[code].setdefault("risk_flags", []).extend(flags)

        _event_risk_cache[cache_key] = detected
        print(f"[signal_processor] event risks checked (iwencai)")
    except Exception as e:
        _event_risk_cache[cache_key] = detected
        print(f"[signal_processor] event risk failed: {e}")
