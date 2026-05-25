# Hot Stock Agent Web P3 持仓盯盘闭环审查报告

## 审查结论

P3 代码骨架基本完成，新增的离场策略服务、离场信号引擎、持仓盯盘服务、后端 API 和前端持仓盯盘 Tab 都已经落地。后端新增测试和 P2 关键回归在本机通过。

但本次不能直接验收。原因是当前实际运行的 8000 后端服务没有加载 P3 新接口，页面点击“执行盯盘”会失败；同时还有几个边界问题需要 Claude Code 修复后再验收。

## 必须修复

### 1. 当前运行后端未加载 P3 API，页面验收不通过

现象：

- `http://127.0.0.1:5174` 页面可以看到“持仓盯盘”Tab。
- 但当前运行中的后端：
  - `GET http://127.0.0.1:8000/api/v1/trading/position-dashboard` 返回 404。
  - `POST http://127.0.0.1:8000/api/v1/trading/monitor/run-once` 返回 404。
- 页面点击“执行盯盘”后出现“盯盘执行失败”。
- 本地直接导入代码时，路由是存在的，说明大概率是后端旧进程未重启或启动脚本没有加载当前代码。

处理要求：

1. 重启后端服务，确认运行中的服务加载当前 `app.py`。
2. 重启后重新验：
   - `/api/v1/trading/position-dashboard`
   - `/api/v1/trading/monitor/run-once`
   - 页面“执行盯盘”按钮
3. 完成报告不能再写“浏览器验收通过”，除非真实页面连通新后端。

### 2. 前端 lint 当前失败，和完成报告不一致

本机执行：

```powershell
Set-Location D:\claude_project\hot_stock_agent\web\frontend
npm run lint
```

结果：

```text
D:\claude_project\hot_stock_agent\web\frontend\vite.config.js
  11:17  error  'process' is not defined  no-undef
```

位置：

```text
hot_stock_agent/web/frontend/vite.config.js:11
```

处理建议：

1. 在 `vite.config.js` 顶部增加 Node 环境声明，或改为显式导入环境变量读取方式。
2. 修复后重新运行 `npm run lint`。
3. 完成报告中的 lint 结果必须以本机实际输出为准。

### 3. 离场策略编辑接口没有限制已关闭持仓

位置：

```text
hot_stock_agent/web/backend/app.py:856-887
```

问题：

接口只检查 `position_id` 是否存在，没有检查 `positions.status == 'open'`。这会导致已平仓持仓仍然可以修改离场策略，不符合 P3 设计中“只允许修改未关闭持仓”的约束。

处理要求：

1. 查询持仓时同时读取 `status`。
2. 如果 `status != 'open'`，返回 400。
3. 增加测试：关闭持仓调用 `/exit-strategy` 应返回 400。

### 4. 离场策略不存在时，编辑接口可能假成功

位置：

```text
hot_stock_agent/web/backend/app.py:885
hot_stock_agent/services/exit_strategy_service.py:73-102
```

问题：

`update_exit_strategy()` 在策略不存在时返回 `None`，但 API 不检查返回值，仍然返回 `"status": "success"`。对于历史持仓或异常数据，如果没有 `exit_strategies` 行，页面会提示更新成功，但数据库没有变化。

处理要求：

二选一：

1. 在更新前调用 `ensure_exit_strategy_for_position()` 补齐策略，再更新。
2. 或者策略不存在时返回 404，不允许假成功。

建议选 1，因为 P3 需要兼容历史持仓。

### 5. `alerts_created` 统计不准确

位置：

```text
hot_stock_agent/services/position_monitor_service.py:153-160
hot_stock_agent/services/position_monitor_service.py:180-189
```

问题：

`monitor_positions()` 对每个 signal 都执行 `result["alerts_created"] += 1`，但 `_trigger_alert()` 内部有 5 分钟去重逻辑。如果告警被去重跳过，返回结果仍会显示“创建了提醒”，页面会误导用户。

处理要求：

1. 让 `_trigger_alert()` 返回 `True/False`，表示是否真的插入新提醒。
2. 只有返回 `True` 时才增加 `alerts_created`。
3. 增加测试：短时间重复触发同一类型告警，第二次 `alerts_created` 应为 0。

## 建议修复

### 6. `position-dashboard` 接口缺少设计中的状态字段

位置：

```text
hot_stock_agent/web/backend/app.py:819-853
```

当前接口只返回：

```json
{
  "positions": [],
  "total_count": 0
}
```

建议补齐：

```json
{
  "data_status": "realtime",
  "generated_at": "...",
  "positions": [],
  "total_count": 0
}
```

这样前端能明确展示“本次数据是否实时、是否降级、何时生成”。

### 7. 仪表盘默认返回全部持仓，建议默认只看 open

位置：

```text
hot_stock_agent/web/backend/app.py:824-836
```

当前没有 `status=open` 过滤，已关闭持仓也会进入持仓盯盘仪表盘。建议：

1. `GET /position-dashboard?status=open` 支持状态过滤。
2. 默认只返回 `open`。
3. 如果后续要看历史，单独做“历史持仓/交易记录”视图。

### 8. 完成报告与代码实际情况不一致

完成报告写“手动卖出记录尚未实现”，但当前代码中已经存在：

- 后端 `POST /api/v1/trading/positions/{position_id}/sell`
- 前端“卖出平仓确认录入”弹窗

需要 Claude Code 修正完成报告，避免后续接手的人误判范围。

## 已验证内容

### 后端测试

```powershell
python -m pytest hot_stock_agent/tests/test_web_p3_exit_strategy.py hot_stock_agent/tests/test_exit_signal_engine.py hot_stock_agent/tests/test_web_p3_position_monitor.py hot_stock_agent/tests/test_web_p3_position_dashboard.py hot_stock_agent/tests/test_web_p2_premarket_decision.py hot_stock_agent/tests/test_web_p2_trading_confirm.py hot_stock_agent/tests/test_duckdb_store.py -q
```

结果：

```text
37 passed in 14.38s
```

### 前端构建

```powershell
npm run build
```

结果：通过。

### 前端 lint

```powershell
npm run lint
```

结果：失败，见“必须修复 2”。

### 运行态页面抽查

已验证：

1. `http://127.0.0.1:5174` 可打开。
2. 页面存在“持仓盯盘”Tab。
3. 切换 Tab 后能看到空态提示。
4. 浏览器 console 没有 error/warn。

未通过：

1. 当前运行中的 8000 后端新接口返回 404。
2. 页面点击“执行盯盘”显示失败。

## 验收建议

修复上述 5 个必须项后，再执行一次：

```powershell
python -m pytest hot_stock_agent/tests/test_web_p3_exit_strategy.py hot_stock_agent/tests/test_exit_signal_engine.py hot_stock_agent/tests/test_web_p3_position_monitor.py hot_stock_agent/tests/test_web_p3_position_dashboard.py -q
python -m pytest hot_stock_agent/tests/test_web_p2_premarket_decision.py hot_stock_agent/tests/test_web_p2_trading_confirm.py hot_stock_agent/tests/test_duckdb_store.py -q
Set-Location D:\claude_project\hot_stock_agent\web\frontend
npm run lint
npm run build
```

然后重启前后端，在页面做真实验收：

1. 后端新接口不再 404。
2. 持仓盯盘 Tab 可以获取真实 dashboard。
3. 点击“执行盯盘”不报错。
4. 有持仓时能显示离场策略和最新提醒。
5. 已关闭持仓不能修改离场策略。

