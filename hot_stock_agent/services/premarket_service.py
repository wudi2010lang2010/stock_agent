import os
import json
import time
import threading
import traceback
from datetime import datetime
from hot_stock_agent.storage.duckdb_store import DuckDBStore
from hot_stock_agent.services.task_service import TaskService

class PremarketService:
    def __init__(self, duckdb_store: DuckDBStore = None):
        # 允许传入 Web 服务持有的全局 DuckDBStore 写连接
        self.duck_store = duckdb_store or DuckDBStore(write_mode=True)

    def run_premarket_task(self, task_id: str, svc: TaskService, stop_event: threading.Event, trade_date: str = None):
        """
        在 TaskRunner 中异步执行的盘前预测服务核心业务逻辑。
        """
        import sqlite3
        from hot_stock_agent.config import settings
        from hot_stock_agent.reports.generator import build_report_output_dir, generate_outputs, print_risk_panels
        from hot_stock_agent.utils.date_utils import get_prev_trade_date, today_str
        from hot_stock_agent.utils.formatters import load_json

        # 1. 确定日期
        if not trade_date:
            trade_date = today_str()

        # 0. 预写式状态机锁定: 创建 workflow_runs running 记录
        run_id = f"pre_{trade_date}_{int(time.time())}"
        base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        sqlite_path = os.path.join(base_dir, "data", "web_system.db")
        
        with sqlite3.connect(sqlite_path) as conn:
            conn.execute(
                "INSERT INTO workflow_runs (run_id, workflow_type, trade_date, task_id, status) VALUES (?, ?, ?, ?, ?)",
                (run_id, "premarket", trade_date, task_id, "running")
            )
            conn.commit()

        try:
            svc.append_task_log(task_id, f"INFO: 盘前筛选服务启动，基准日期={trade_date}，RunID={run_id}")
            svc.update_task_progress(task_id, 5, "running")

            # 判断报告是否已存在
            output_dir = build_report_output_dir(trade_date, None)
            
            # 导入打分与筛选依赖
            from hot_stock_agent.agents.processors import copilot_reasoning, rank_aggregator, scoring_engine
            from hot_stock_agent.agents.supervisor import build_candidate_pool_with_meta, run_collectors
            from hot_stock_agent.context.overnight_context import (
                build_empty_overnight_context,
                enrich_overnight_context_from_collectors,
                write_overnight_context_files,
            )
            from hot_stock_agent.context.capital_tide import apply_capital_tide_to_context
            from hot_stock_agent.context.refine_pool import build_refine_pool
            from hot_stock_agent.agents.collectors import concept as concept_collector
            from hot_stock_agent.utils.tushare_client import get_stock_basic_cached
            from hot_stock_agent.agents.processors.rank_aggregator import build_reason_short
            from hot_stock_agent.agents.processors.news_risk_adjuster import apply_news_risk_adjustment
            from hot_stock_agent.reports.quality_report import write_quality_report

            prev_date = get_prev_trade_date(trade_date, 1)
            prev_date2 = get_prev_trade_date(trade_date, 2)
            svc.append_task_log(task_id, f"INFO: 前一交易日: {prev_date}, 前二交易日: {prev_date2}")

            if svc.is_task_cancelled(task_id):
                raise InterruptedError("Task cancelled")

            # 2. 候选池计算
            svc.append_task_log(task_id, "STAGE 1: 正在计算候选池...")
            stage_start = time.perf_counter()
            stage_timings = {}
            
            overnight_context = build_empty_overnight_context(trade_date, prev_date)
            
            try:
                candidate_result = build_candidate_pool_with_meta(prev_date, overnight_context=overnight_context)
            except Exception as e:
                svc.append_task_log(task_id, f"CRITICAL ERROR: 候选池构建失败! 本地历史伪装防线触发，系统已拦截。原异常: {e}")
                raise e
                
            stage_timings["candidate_pool"] = time.perf_counter() - stage_start
            candidates = candidate_result["candidates"]
            
            if not candidates:
                svc.append_task_log(task_id, "WARNING: 候选池为空，程序退出。")
                svc.update_task_progress(task_id, 100, "success")
                with sqlite3.connect(sqlite_path) as conn:
                    conn.execute("UPDATE workflow_runs SET status = 'success', summary = '候选池为空' WHERE run_id = ?", (run_id,))
                return
                
            svc.append_task_log(task_id, f"SUCCESS: 候选池计算完成，个股数量={len(candidates)}")
            svc.update_task_progress(task_id, 20, "running")

            if svc.is_task_cancelled(task_id):
                raise InterruptedError("Task cancelled")

            # 3. 运行收集器
            svc.append_task_log(task_id, "STAGE 2: 正在收集技术、人气与资金流等底层指标数据...")
            stage_start = time.perf_counter()
            
            try:
                collector_results = run_collectors(
                    candidates,
                    trade_date,
                    prev_date,
                    prev_date2,
                    include_concept=False,
                    market_context_basis_date=prev_date,
                    market_context_basis_label="上一交易日收盘",
                )
            except Exception as e:
                svc.append_task_log(task_id, f"CRITICAL ERROR: 指标数据采集失败! {e}")
                raise e
                
            stage_timings["collectors"] = time.perf_counter() - stage_start
            svc.update_task_progress(task_id, 45, "running")

            if svc.is_task_cancelled(task_id):
                raise InterruptedError("Task cancelled")

            # 4. 概念与板块采集
            svc.append_task_log(task_id, "STAGE 3: 正在增量补全题材概念数据...")
            stage_start = time.perf_counter()
            collector_results["concept"] = concept_collector.collect_light(trade_date)
            stage_timings["concept_light"] = time.perf_counter() - stage_start
            
            overnight_context = enrich_overnight_context_from_collectors(overnight_context, collector_results)
            overnight_context = apply_capital_tide_to_context(overnight_context, collector_results.get("market_context"))
            
            from hot_stock_agent.context.overnight_context import apply_layer3_news_to_context
            news_cutoff = f"{trade_date[:4]}-{trade_date[4:6]}-{trade_date[6:]} 08:30:00"
            overnight_context = apply_layer3_news_to_context(overnight_context, [], cutoff_time=news_cutoff)

            cycle_data = load_json(settings.CYCLE_FILE) or {}
            cycle = cycle_data.get("cycle", "混沌")
            defense_mode = cycle_data.get("defense_mode", False)
            weights = settings.ADAPTIVE_WEIGHTS.get(cycle, settings.DEFAULT_WEIGHTS)
            
            from hot_stock_agent.context.market_permission import apply_market_permission_to_context
            market_ctx = collector_results.get("market_context")
            if market_ctx is not None:
                apply_market_permission_to_context(
                    market_ctx,
                    {"cycle": cycle, "defense_mode": defense_mode},
                    overnight_context.get("capital_tide", {}),
                )
            svc.update_task_progress(task_id, 55, "running")

            if svc.is_task_cancelled(task_id):
                raise InterruptedError("Task cancelled")

            # 5. 初排粗排打分与精查池
            svc.append_task_log(task_id, "STAGE 4: 正在进行初排评分与精查池收敛...")
            stage_start = time.perf_counter()
            
            sorted_signals = scoring_engine.calculate_scores(
                collector_results.get("popularity", {}),
                collector_results.get("capital_flow", {}),
                collector_results.get("technical", {}),
                collector_results.get("concept", {}),
                collector_results.get("institutional", {}),
                candidates,
                weights=weights,
                cycle=cycle,
                overnight_context=overnight_context,
            )
            stage_timings["first_scoring"] = time.perf_counter() - stage_start

            refine_result = build_refine_pool(
                sorted_signals,
                candidate_result.get("meta", {}),
                max_size=getattr(settings, "REFINE_POOL_MAX_SIZE", 50),
                coarse_top_n=getattr(settings, "REFINE_POOL_COARSE_TOP_N", 40),
            )
            refine_codes = refine_result["codes"]
            overnight_context["refine_pool"] = refine_result["meta"]
            svc.append_task_log(task_id, f"INFO: 精查池收敛完成，精选个股数={len(refine_codes)}")

            # 二次概念精查
            collector_results["concept"] = concept_collector.collect_for_refine_pool(refine_codes, trade_date)
            overnight_context = enrich_overnight_context_from_collectors(overnight_context, collector_results)
            
            # 二次评分
            sorted_signals = scoring_engine.calculate_scores(
                collector_results.get("popularity", {}),
                collector_results.get("capital_flow", {}),
                collector_results.get("technical", {}),
                collector_results.get("concept", {}),
                collector_results.get("institutional", {}),
                candidates,
                weights=weights,
                cycle=cycle,
                overnight_context=overnight_context,
            )
            signals = sorted_signals
            svc.update_task_progress(task_id, 75, "running")

            if svc.is_task_cancelled(task_id):
                raise InterruptedError("Task cancelled")

            # 6. 冲突判定与多因子聚合
            svc.append_task_log(task_id, "STAGE 5: 正在进行 Copilot 逻辑冲突检测与综合排序...")
            stage_start = time.perf_counter()
            
            conflict_results = copilot_reasoning.detect_conflicts(
                signals,
                candidates,
                collector_results.get("popularity", {}),
                collector_results.get("capital_flow", {}),
                collector_results.get("technical", {}),
                collector_results.get("concept", {}),
                trade_date=trade_date,
            )
            stage_timings["conflict_detection"] = time.perf_counter() - stage_start

            for code in signals:
                if code in conflict_results:
                    cr = conflict_results[code]
                    signals[code]["conflict_alerts"] = cr.get("conflict_alerts", [])
                    signals[code]["game_state"] = cr.get("game_state", "")
                    signals[code]["is_alpha"] = cr.get("is_alpha", False)
                    signals[code]["alpha_type"] = cr.get("alpha_type", "")

            basic_df = get_stock_basic_cached()
            name_map = {}
            if basic_df is not None and not basic_df.empty:
                name_map = basic_df.set_index("ts_code")["name"].to_dict()

            concept_detail_df = collector_results.get("concept", {}).get("concept_detail")
            concept_map = {}
            if concept_detail_df is not None and not concept_detail_df.empty:
                for code in candidates:
                    concepts = concept_detail_df[concept_detail_df["ts_code"] == code]["concept_name"].tolist()
                    concept_map[code] = concepts

            for code in signals:
                sig = signals[code]
                sig["reason_short"] = build_reason_short(sig.get("raw", {}))
                sig["name"] = name_map.get(code, "")

            for code in sorted_signals:
                if code in name_map:
                    sorted_signals[code]["name"] = name_map[code]
                if code in signals:
                    sorted_signals[code]["reason_short"] = signals[code].get("reason_short", "")
                sorted_signals[code]["capital_tide"] = overnight_context.get("capital_tide", {})

            predictions = rank_aggregator.aggregate_ranks(sorted_signals, conflict_results, concept_map)
            top20_codes = [item["ts_code"] for item in predictions[:20]]

            overnight_context = apply_layer3_news_to_context(overnight_context, top20_codes, cutoff_time=news_cutoff)
            predictions = apply_news_risk_adjustment(predictions, overnight_context.get("stock_news_risks", {}))
            
            for code in signals:
                if code in overnight_context.get("stock_news_risks", {}):
                    signals[code].setdefault("raw", {})["stock_news_risks"] = overnight_context["stock_news_risks"][code]
                    
            svc.update_task_progress(task_id, 85, "running")

            if svc.is_task_cancelled(task_id):
                raise InterruptedError("Task cancelled")

            # 7. 写入快照与持久化
            svc.append_task_log(task_id, "STAGE 6: 正在持久化报告快照并写入双库...")
            
            # 报告落盘
            report_stage_start = time.perf_counter()
            write_overnight_context_files(overnight_context, output_dir)
            full_data, report_input_data = generate_outputs(
                predictions, market_ctx, trade_date, "pre_market", cycle, 
                defense_mode, weights, output_dir=output_dir, 
                collector_results=collector_results, overnight_context=overnight_context
            )
            stage_timings["report_generation"] = time.perf_counter() - report_stage_start
            stage_timings["total"] = time.perf_counter() - time.perf_counter()

            # 将预测 Markdown 写入 SQLite reports 表
            with sqlite3.connect(sqlite_path) as conn:
                report_path = os.path.join(output_dir, "premarket_report.md")
                content_markdown = ""
                if os.path.exists(report_path):
                    with open(report_path, "r", encoding="utf-8") as f:
                        content_markdown = f.read()
                conn.execute(
                    "INSERT INTO reports (report_id, run_id, trade_date, report_type, content_markdown, structured_data_json) VALUES (?, ?, ?, ?, ?, ?)",
                    (f"rep_pre_{trade_date}", run_id, trade_date, "premarket", content_markdown, json.dumps(report_input_data, ensure_ascii=False))
                )
                conn.commit()
            # 核心：将 Top20 预测快照保存到 DuckDB
            created_at_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            
            # 使用 portalocker 安全写锁写入 duckdb
            with self.duck_store.get_conn(write_mode=True) as duck_conn:
                for idx, item in enumerate(predictions[:20]):
                    code = item["ts_code"]
                    name = item.get("name", "")
                    snapshot_id = f"snap_pre_{trade_date}_{code}"
                    
                    rank = idx + 1
                    # 依据排名进行物理分桶
                    if rank <= 3:
                        candidate_bucket = "core_1_3"
                    elif rank <= 10:
                        candidate_bucket = "backup_4_10"
                    else:
                        candidate_bucket = "watch_11_20"
                        
                    layer = item.get("layer", "A")
                    total_score = float(item.get("total_score", 0.0))
                    first_score = float(item.get("first_score", 0.0))
                    
                    theme = item.get("concept_primary", "") or (",".join(concept_map.get(code, []))[:100])
                    buy_trigger = item.get("reason_short", "")
                    
                    # 提取昨收价作为基准参考价
                    reference_price = 0.0
                    tech = collector_results.get("technical", {})
                    daily_df = tech.get("daily_basic") if isinstance(tech, dict) else None
                    if daily_df is not None and hasattr(daily_df, 'columns'):
                        row = daily_df[daily_df["ts_code"] == code]
                        if not row.empty:
                            reference_price = float(row.iloc[0].get("close", 0) or row.iloc[0].get("pre_close", 0))
                    
                    score_details_json = json.dumps({
                        "rank": rank,
                        "first_score": first_score,
                        "final_score": total_score,
                        "theme_advantages": item.get("theme_advantages", []),
                        "conflict_alerts": item.get("conflict_alerts", []),
                        "game_state": item.get("game_state", ""),
                        "reason_short": buy_trigger
                    }, ensure_ascii=False)
                    
                    duck_conn.execute("""
                        INSERT OR REPLACE INTO strategy_snapshots (
                            snapshot_id, run_id, trade_date, rank, candidate_bucket, code, name, layer, 
                            total_score, first_score, score_details_json, theme, buy_trigger_condition, 
                            reference_price, reference_price_source, reference_price_time, created_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """, (
                        snapshot_id, run_id, trade_date, rank, candidate_bucket, code, name, layer, 
                        total_score, first_score, score_details_json, theme, buy_trigger, 
                        reference_price, "yesterday_close", trade_date, created_at_str
                    ))
                    
            # 全部无误写入后，状态变更为 success
            with sqlite3.connect(sqlite_path) as conn:
                conn.execute(
                    "UPDATE workflow_runs SET status = 'success', finished_at = CURRENT_TIMESTAMP WHERE run_id = ?",
                    (run_id,)
                )
                conn.commit()

            svc.append_task_log(task_id, f"SUCCESS: 盘前双库状态机写入确认完毕 (RunID: {run_id})。")
            svc.update_task_progress(task_id, 100, "success")

        except Exception as e:
            # 捕获异常，强制置为 failed
            err_stack = traceback.format_exc()
            with sqlite3.connect(sqlite_path) as conn:
                conn.execute(
                    "UPDATE workflow_runs SET status = 'failed', finished_at = CURRENT_TIMESTAMP, summary = ? WHERE run_id = ?",
                    (f"执行失败: {str(e)}\n\n{err_stack}", run_id)
                )
                conn.commit()
            raise e
