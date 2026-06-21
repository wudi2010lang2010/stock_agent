# P7.5-D 交易日历接入完成报告

**日期:** 2026-06-04
**范围:** P7.5-D A 股交易日历接入调度系统
**状态:** 全部完成

---

## 1. 测试结果

| 测试套件 | 数量 | 结果 |
|---------|------|------|
| test_web_p75_trading_calendar_service | 7 | ✅ 全部通过 |
| test_web_p75_scheduler_service | 24 | ✅ 全部通过 |
| test_web_p75_api_contract | 15 | ✅ 全部通过 |
| 其他回归（P7.6/P6/调度/维护） | 3 | ✅ 全部通过 |
| **合计** | **49** | **全部通过** |

前端验证：

- `npm run lint` → 0 error, 9 warning（均为预存 warning）
- `npm run build` → 构建成功

---

## 2. 页面验收结果

定时任务 Tab 新增交易日历状态条：

- **开市日**: 绿色背景，显示"今日开市，下一交易日 YYYY-MM-DD"
- **休市日**: 红色背景，显示"今日休市，自动调度已跳过，下一交易日 YYYY-MM-DD"
- **日历不可用**: 红色背景，显示"交易日历不可用，自动调度已保护性暂停"

手动执行行为：

- 休市日点击"执行一次"→ 返回 warn 级别 toast：`"仅用于调试或复盘，不代表盘中实时决策"`
- 开市日点击"执行一次"→ 返回 success 级别 toast：`"任务已提交执行"`
- 任务执行完成后自动刷新定时任务列表

---

## 3. 休市日自动跳过规则

`SchedulerService.tick()` 中新增交易日历检查：

1. 从 `trade_calendar` 表查询当天是否开市
2. 若日历缺失或标记为休市 → 该 job 的 `next_run` 滚动到下一交易日，不触发任务
3. 若日历不可用（表不存在等异常） → 同样保护性跳过，不抛出异常
4. 滚动逻辑：查找 `trade_calendar` 表中 `is_open=1` 且日期 > 当前的首条记录；若找不到则保持当前 `next_run` 不变

手动执行不受日历限制（`manual=True` 跳过日历检查），但 API 响应中会附带 `manual_warning` 字段。

---

## 4. 手动执行 warning 行为

| 场景 | 日历状态 | API 响应 | 页面展示 |
|------|---------|---------|---------|
| 开市日手动执行 | open | `status=started`，无 warning | success toast "任务已提交执行" |
| 休市日手动执行 | closed | `status=started`，`manual_warning="仅用于调试或复盘，不代表盘中实时决策"` | warn toast 展示 warning |
| 日历缺失手动执行 | unknown | `status=started`，`manual_warning` 同上 | warn toast 展示 warning |

warning 文案统一为：`"仅用于调试或复盘，不代表盘中实时决策"`，使用 warn 级别 toast（金色左边框）。

---

## 5. 仍未解决的边界

1. **Tushare 日历同步依赖网络**: `sync_calendar` 需要 Tushare API 可用；若 Tushare 不可用，日历表可能缺失后续日期。当前处理：缺失时保护性跳过，不崩溃。
2. **DuckDB 表不存在时的容错**: `get_day_status` 在 `trade_calendar` 表不存在时返回 `unknown` 状态，不会抛异常。
3. **跨年日历**: 当前同步逻辑不自动跨年；需要用户手动触发 `POST /api/v1/calendar/sync` 填充新年度数据。
4. **全量回归测试阻塞**: 历史测试段存在长时间阻塞问题，本次定向回归使用 `--ignore` 跳过。

---

## 6. 文件变更清单

| 文件 | 操作 | 说明 |
|------|------|------|
| `services/trading_calendar_service.py` | 新建 | 日历查询、同步、状态判断 |
| `services/data_sync_service.py` | 修改 | 数据同步后自动写入日历表 |
| `services/scheduler_service.py` | 修改 | tick 新增日历检查、手动执行 warning |
| `web/backend/app.py` | 修改 | 新增 calendar API、修改 scheduler API |
| `web/frontend/src/App.jsx` | 修改 | 日历状态条、warning toast |
| `web/frontend/src/index.css` | 修改 | 新增 warn toast 样式 |
| `tests/test_web_p75_trading_calendar_service.py` | 新建 | 7 个日历服务测试 |
| `tests/test_web_p75_scheduler_service.py` | 修改 | 新增 3 个日历相关调度测试 |
| `tests/test_web_p75_api_contract.py` | 修改 | 新增 3 个日历 API 契约测试 |
