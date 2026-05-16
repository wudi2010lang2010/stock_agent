# 工作区分类报告 2026-05-16

## 背景

V3.10 已拆分为两个提交：

- `5242f1e chore: archive accumulated v3 support changes`
- `783735b feat: finalize v310 market context`

当前分支仍有较多未提交改动。本报告只做分类，不删除、不回退、不提交业务代码。

## 当前脏状态概览

- `git status --short` 共约 91 条。
- V3.10 相关代码文件已在 `783735b` 后干净。
- `hot_stock_agent/CONTEXT_INDEX.md` 仍为未跟踪文件，本轮已更新为 V3.10 完成状态。

## 建议分类

### A. 可作为上下文归档提交

- `hot_stock_agent/CONTEXT_INDEX.md`
- `hot_stock_agent/WORKTREE_CLASSIFICATION_20260516.md`

用途：记录当前工程状态和后续入口，便于下一轮只读少量上下文。

### B. 应优先忽略或清理的生成物

- `hot_stock_agent/agents/collectors/__pycache__/*.pyc`
- `hot_stock_agent/agents/processors/__pycache__/*.pyc`

建议：后续确认 `.gitignore` 是否覆盖 `__pycache__/` 和 `*.pyc`；若已覆盖，可单独清理工作区中的已跟踪 pyc 改动。不要和业务代码混提。

### C. 运行状态文件，不建议混入功能提交

- `hot_stock_agent/state/blacklist.json`
- `hot_stock_agent/state/cycle.json`

建议：除非明确要固化某次运行状态，否则保持不提交或单独处理。

### D. 需要单独审查的既有业务代码改动

- `hot_stock_agent/agents/collectors/capital_flow.py`
- `hot_stock_agent/agents/collectors/concept.py`
- `hot_stock_agent/agents/collectors/institutional.py`
- `hot_stock_agent/agents/collectors/popularity.py`
- `hot_stock_agent/agents/collectors/technical.py`
- `hot_stock_agent/agents/processors/rank_aggregator.py`
- `hot_stock_agent/agents/processors/scoring_engine.py`
- `hot_stock_agent/agents/supervisor.py`
- `hot_stock_agent/main.py`
- `hot_stock_agent/models/state.py`
- `hot_stock_agent/reports/generator.py`
- `hot_stock_agent/scripts/run_backtest.py`
- `hot_stock_agent/scripts/run_intraday_check.py`
- `hot_stock_agent/scripts/run_opening_check.py`
- `hot_stock_agent/scripts/run_premarket.py`
- `hot_stock_agent/utils/baostock_client.py`
- `hot_stock_agent/utils/state_manager.py`

建议：按版本或主题拆分，例如候选池、报告输出、回测、盘中流程、状态管理。不要在 V3.11 开发前继续叠加。

### E. 未跟踪但可能属于 V3.2-V3.9 支撑资产

- `hot_stock_agent/context/`
- `hot_stock_agent/reports/quality_report.py`
- `hot_stock_agent/utils/local_data_store.py`
- `hot_stock_agent/utils/news_client.py`
- `hot_stock_agent/agents/processors/news_risk_adjuster.py`
- `hot_stock_agent/tests/test_v32_*.py`
- `hot_stock_agent/tests/test_v33_*.py`
- `hot_stock_agent/tests/test_v34_fast_cache.py`
- `hot_stock_agent/tests/test_v35_concept_empty_reason.py`
- `hot_stock_agent/tests/test_v36_quality_report.py`
- `hot_stock_agent/tests/test_v37_collector_meta.py`
- `hot_stock_agent/tests/test_v38_popularity_fast_source.py`
- `hot_stock_agent/tests/test_v39_capital_flow_fast_path.py`
- `hot_stock_agent/tests/test_v3_*.py`

建议：这些文件很可能是当前测试通过所依赖的支撑资产，应尽快按历史版本或功能模块归档提交；否则后续全量测试依赖未跟踪文件，复现性较差。

### F. 根目录历史/外部资料

- 根目录历史 Markdown、`docs/`、`.agents/`、`CLAUDE.md`、`AGENTS.md` 等。

建议：继续遵守 `AGENTS.md`，不要默认读取或混入 `hot_stock_agent` 的 V3 功能提交。是否提交应单独决策。

## 下一步建议

1. 提交 A 类上下文归档。
2. 单独处理 B/C 类生成物和运行状态。
3. 对 D/E 类做一次“当前测试依赖资产”归档，保证 `88 passed` 可复现。
4. 再进入 V3.11，优先优化 `candidate_pool`。
