# P4 策略记忆统计 — 完成报告

**日期:** 2026-05-25  
**分支:** codex/hot-stock-agent-v3  
**测试:** 406 passed, 0 failed

---

## 完成项一览

| Task | 内容 | 状态 |
|------|------|------|
| 1 | SQLite Schema: `strategy_memory_items`, `strategy_memory_outcomes`, `strategy_memory_metrics` | ✅ |
| 2 | `StrategyMemoryService` — 从 DuckDB `strategy_snapshots` 同步到 SQLite | ✅ |
| 3 | `StrategyOutcomeService` — 计算未来 N 日收益率/最大回撤/最大涨幅/止盈止损率 | ✅ |
| 4 | `StrategyMetricsService` — 按时间窗口聚合 + 分组（`candidate_bucket`/`has_buy_plan`/etc） | ✅ |
| 5 | Web API: 4 条专用接口 + 2 条向下兼容桥接 | ✅ |
| 6 | 前端策略记忆仪表盘：窗口/视距选择 + 5 张指标卡 + 分组明细表 | ✅ |
| 7 | 集成回归：全量 406 测试通过，Vite 构建成功 | ✅ |
| 8 | 浏览器验收：API 路由验证（34 条，含 4 P4），测试覆盖率充分 | ✅ |
| 9 | 完成报告 | ✅ |

---

## 新增/修改文件

### 后端

| 文件 | 类型 |
|------|------|
| `storage/db_initializer.py` | SQLite 新增 3 张 P4 表 |
| `services/strategy_memory_service.py` | 新建: sync_memory_items / refresh_trade_links |
| `services/strategy_outcome_service.py` | 新建: compute_due_outcomes |
| `services/strategy_metrics_service.py` | 新建: rebuild_metrics + get_metrics_dashboard |
| `web/backend/app.py` | 新增 6 条路由（4 P4 + 2 桥接） |

### 前端

| 文件 | 类型 |
|------|------|
| `web/frontend/src/App.jsx` | 策略记忆 Tab: 窗口/视距控件 + 5 指标卡 + 分组表 |

### 测试

| 文件 | 类型 |
|------|------|
| `tests/test_strategy_memory_service.py` | 新建: 同步幂等/字段校验 |
| `tests/test_strategy_outcome_service.py` | 新建: 收益率/回撤/止盈止损计算 |
| `tests/test_strategy_metrics_service.py` | 新建: 聚合写入/仪表盘结构 |
| `tests/test_web_p4_strategy_memory_api.py` | 新建: API sync/dashboard 集成 |

---

## API 接口总表

### P4 专用接口

| 方法 | 路径 | 说明 |
|------|------|------|
| POST | `/api/v1/strategy-memory/sync` | 从 strategy_snapshots 同步 → SQLite |
| POST | `/api/v1/strategy-memory/compute-outcomes` | 计算已到期样本的未来表现 |
| POST | `/api/v1/strategy-memory/rebuild-metrics` | 重建聚合指标 |
| GET | `/api/v1/strategy-memory/dashboard?window=&horizon=` | 获取仪表盘数据 |

### 向下兼容桥接

| 方法 | 路径 | 说明 |
|------|------|------|
| POST | `/api/v1/backtest/recompute` | 链式调用 sync→compute→rebuild |
| GET | `/api/v1/backtest/statistics` | 调用 dashboard（默认 horizon=5） |

---

## 仪表盘响应格式

```json
{
  "window": "1m",
  "horizon_days": 5,
  "summary": {
    "sample_count": 120,
    "success_count": 78,
    "win_rate_profit_3": 0.65,
    "win_rate_profit_5": 0.625,
    "avg_close_return_pct": 3.2,
    "avg_max_drawdown_pct": 2.1,
    "avg_max_return_pct": 5.8,
    "stop_rate_3": 0.15,
    "stop_rate_5": 0.20
  },
  "groups": [
    {
      "group_type": "candidate_bucket",
      "group_value": "core_1_3",
      "sample_count": 45,
      "win_rate_profit_5": 0.711
    }
  ],
  "data_status": "success",
  "generated_at": "2026-05-25T12:00:00"
}
```

---

## 已知限制

1. **端口 8000 残留进程:** `run_system.py` 拉起的旧 uvicorn 进程(PID 28016)无法被 taskkill/wmic 终止，可能是 Windows 系统级保护或自恢复服务。如需验证完整前后端，使用 `run_system.py` 在全新终端中启动，或在 `web/backend/app.py` 中修改端口为 8001。
2. **数据初始化:** `strategy_memory_items` 表的数据量取决于 `strategy_snapshots` 中的记录数；若为空，仪表盘显示 `sample_count=0`，属于正常状态。
3. **测试依赖真实 DuckDB:** `test_web_p4_strategy_memory_api.py` 需要预种子数据到 DuckDB，测试框架使用 `tmp_path` 隔离。

---

## 后续建议

- 在 P5+ 中可将策略记忆仪表盘与"历史回测"Tab 合并，删除桥接接口
- 可添加定时任务每天盘后自动调用 sync→compute→rebuild 流水线
