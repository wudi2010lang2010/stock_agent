"""P-2 AI 评审服务 — 从 app_settings 读取 LLM 配置，调用 OpenAI 兼容接口并写入 ai_reviews。"""
from __future__ import annotations

import json
import uuid
import requests
from datetime import datetime

from hot_stock_agent.storage.sqlite_store import SQLiteStore
from hot_stock_agent.storage.duckdb_store import DuckDBStore


def _uuid_short():
    return uuid.uuid4().hex[:8]


class AIReviewService:
    def __init__(self, sqlite_store: SQLiteStore, duck_store: DuckDBStore):
        self.sqlite_store = sqlite_store
        self.duck_store = duck_store

    def run_review(self, trade_date: str, run_id: str, scope: str = "premarket_decision") -> dict:
        # 1. 读取 LLM 配置
        with self.sqlite_store.get_conn() as conn:
            rows = conn.execute(
                "SELECT key, value FROM app_settings WHERE key IN ('llm_provider', 'llm_api_base', 'llm_api_key', 'llm_model')"
            ).fetchall()
        config = {r["key"]: r["value"] for r in rows}

        provider = config.get("llm_provider", "")
        api_base = config.get("llm_api_base", "")
        api_key = config.get("llm_api_key", "")
        model = config.get("llm_model", "")

        if not all([api_base, api_key, model]):
            return {"status": "not_configured", "message": "LLM 配置不完整，请先设置 API 地址、密钥和模型。"}

        # 2. 读取盘前决策 DTO 作为 prompt 输入
        from hot_stock_agent.services.premarket_decision_service import PremarketDecisionService
        decision_service = PremarketDecisionService(self.sqlite_store, self.duck_store)
        decision = decision_service.get_decision(trade_date)

        if decision["status"] != "success":
            return {"status": "no_decision_data", "message": "无成功盘前决策数据，无法执行 AI 评审。"}

        if decision["run"]["run_id"] != run_id:
            return {"status": "run_id_mismatch", "message": f"传入 run_id ({run_id}) 与当前最新成功 run ({decision['run']['run_id']}) 不匹配，拒绝跨 run 评审。"}

        prompt = self._build_prompt(decision)

        # 3. 调用 LLM
        review_id = f"ai_rev_{_uuid_short()}"
        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        try:
            resp = requests.post(
                f"{api_base.rstrip('/')}/chat/completions",
                headers={
                    "Authorization": f"Bearer {api_key}",
                    "Content-Type": "application/json",
                },
                json={
                    "model": model,
                    "messages": [
                        {"role": "system", "content": "你是一名资深A股量化策略分析师，请对以下盘前预测进行专业复核。"},
                        {"role": "user", "content": prompt},
                    ],
                    "temperature": 0.3,
                },
                timeout=120,
            )
            resp.raise_for_status()
            body = resp.json()
            content = body["choices"][0]["message"]["content"]

            status = "success"
            error_message = None
        except Exception as e:
            content = f"AI 评审调用失败: {e}"
            status = "failed"
            error_message = str(e)

        # 4. 写入 ai_reviews
        with self.sqlite_store.get_conn() as conn:
            conn.execute("""
                INSERT INTO ai_reviews (review_id, run_id, trade_date, scope, model_provider,
                    model_name, status, content_markdown, error_message, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (review_id, run_id, trade_date, scope, provider, model,
                  status, content, error_message, now_str))

        return {
            "status": status,
            "review_id": review_id,
            "message": "AI 评审完成" if status == "success" else error_message,
        }

    def _build_prompt(self, decision: dict) -> str:
        core = decision["candidates"]["core_1_3"]
        backup = decision["candidates"]["backup_4_10"]
        watch = decision["candidates"]["watch_11_20"]
        run = decision.get("run", {}) or {}
        report = decision.get("report", {}) or {}

        lines = ["你是一名资深A股量化策略分析师，请对以下盘前Top20预测进行专业复核。\n"]

        # 运行概览
        lines.append("## 运行概览")
        lines.append(f"- 工作流: {run.get('run_id', '--')}")
        lines.append(f"- 数据质量: {run.get('data_quality', '--')}")
        if report.get("content_markdown"):
            summary_text = report["content_markdown"][:600]
            lines.append(f"- 报告摘要: {summary_text}")

        # 解析 structured_data 获取全局上下文
        sd_raw = report.get("structured_data_json", "")
        sd = {}
        if sd_raw:
            try:
                sd = json.loads(sd_raw)
            except (json.JSONDecodeError, TypeError):
                pass
        gdq = sd.get("global_data_quality", {}) or {}
        mc = sd.get("market_context", {}) or {}
        lines.append(f"- 全局数据质量: {gdq.get('status', '--')}")
        if gdq.get("affects"):
            lines.append(f"- 数据质量影响: {', '.join(gdq['affects'])}")
        lines.append(f"- 市场状态: {mc.get('market_permission', '--')} (涨{ mc.get('up_count', 0) }跌{ mc.get('down_count', 0) }, 成交额{mc.get('total_amount', 0):.0f}亿)" if mc.get('total_amount', 0) > 0 else f"- 市场状态: {mc.get('market_permission', '--')}")
        lines.append(f"- 主线周期: {sd.get('cycle', '--')}")
        lines.append(f"- 防守模式: {'是' if sd.get('defense_mode') else '否'}")

        # 逐层候选详情
        def _fmt_strategy(s: dict) -> str:
            ts = s.get("trading_strategy", {}) or {}
            parts = []
            if ts.get("buy_timing"):
                parts.append(f"  买入时机: {ts['buy_timing']}")
            if ts.get("position_suggestion"):
                parts.append(f"  仓位: {ts['position_suggestion']}")
            if ts.get("entry_conditions"):
                parts.append(f"  入场条件: {'; '.join(ts['entry_conditions'])}")
            if ts.get("take_profit_strategy"):
                parts.append(f"  止盈: {'; '.join(ts['take_profit_strategy'])}")
            if ts.get("stop_loss_strategy"):
                parts.append(f"  止损: {'; '.join(ts['stop_loss_strategy'])}")
            if ts.get("invalid_conditions"):
                parts.append(f"  放弃条件: {'; '.join(ts['invalid_conditions'])}")
            rp = s.get("reference_price")
            if rp and rp > 0:
                parts.append(f"  参考价: {rp:.2f} (来源:{s.get('reference_price_source', '--')})")
            return "\n".join(parts)

        lines.append(f"\n## 核心池 Top1-3 ({len(core)}只)")
        for c in core:
            lines.append(f"\n### #{c['rank']} {c['name']}({c['code']}) 评分{c['total_score']:.1f}")
            lines.append(f"题材: {c.get('theme', '--')}")
            lines.append(f"买入触发: {c.get('buy_trigger_condition', '--')}")
            lines.append(_fmt_strategy(c))

        lines.append(f"\n## 备选池 Top4-10 ({len(backup)}只)")
        for c in backup:
            lines.append(f"\n### #{c['rank']} {c['name']}({c['code']}) 评分{c['total_score']:.1f}")
            lines.append(f"题材: {c.get('theme', '--')}")
            strat = _fmt_strategy(c)
            if strat:
                lines.append(strat)

        lines.append(f"\n## 观察池 Top11-20 ({len(watch)}只)")
        for c in watch[:5]:
            lines.append(f"- #{c['rank']} {c['name']}({c['code']}) 评分{c['total_score']:.1f} 题材:{c.get('theme', '--')}")

        lines.append("\n请从以下维度给出专业复核意见：")
        lines.append("1. 核心池标的筛选逻辑是否合理（题材强度、评分分布）")
        lines.append("2. 各标的交易策略（止盈/止损/放弃条件）是否与市场环境匹配")
        lines.append("3. 数据质量缺陷对决策的影响程度")
        lines.append("4. 整体仓位与风险敞口建议")

        return "\n".join(lines)
