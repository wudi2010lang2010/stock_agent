"""ExitSignalEngine — 纯逻辑引擎，将持仓、离场策略和实时价格转换为提醒信号。

输入: position dict, strategy dict, current_price, now (datetime)
输出: (signals: list[dict], runtime_updates: dict)

该模块不访问数据库，不调用网络，纯数学计算，便于单元测试。
"""
from __future__ import annotations

from datetime import datetime
from typing import Optional


def evaluate_exit_signals(
    position: dict,
    strategy: dict,
    current_price: float,
    now: Optional[datetime] = None,
) -> tuple[list[dict], dict]:
    """评估持仓在当前价格下是否触发离场信号。

    Args:
        position: position dict, 至少包含 cost_price.
        strategy: exit_strategy dict, 至少包含:
            stop_loss_pct, target_profit_pct, trailing_trigger_pct,
            trailing_drawdown_pct, is_trailing_active,
            highest_price_since_open, highest_profit_pct, trigger_status.
        current_price: 当前实时价格。
        now: 当前时间，用于信号时间戳。默认 datetime.now().

    Returns:
        (signals, runtime_updates):
            signals: list[dict] 每个 signal 包含 alert_type, severity, message, return_pct, trigger_price.
            runtime_updates: dict 更新到 exit_strategies 运行态字段。
    """
    if now is None:
        now = datetime.now()

    cost_price = position.get("cost_price", 0.0) or 0.0
    if cost_price <= 0:
        return [], {}

    return_pct = round((current_price - cost_price) / cost_price * 100, 2)
    signals: list[dict] = []
    runtime_updates: dict = {}

    stop_loss_pct = strategy.get("stop_loss_pct") or -5.0
    target_profit_pct = strategy.get("target_profit_pct") or 10.0
    trailing_trigger_pct = strategy.get("trailing_trigger_pct") or 5.0
    trailing_drawdown_pct = strategy.get("trailing_drawdown_pct") or 1.5
    is_trailing_active = strategy.get("is_trailing_active", 0) or 0
    highest_price = strategy.get("highest_price_since_open")
    highest_profit_pct = strategy.get("highest_profit_pct", 0.0) or 0.0
    trigger_status = strategy.get("trigger_status", "none") or "none"

    # 更新最高价和最高收益
    if highest_price is None or current_price > highest_price:
        highest_price = current_price
        runtime_updates["highest_price_since_open"] = highest_price
    if return_pct > highest_profit_pct:
        highest_profit_pct = return_pct
        runtime_updates["highest_profit_pct"] = highest_profit_pct

    # 1. 安全护栏 — risk_drawdown (独立于用户 stop_loss_pct)
    if return_pct <= -5.0:
        signals.append({
            "alert_type": "risk_drawdown_5",
            "severity": "critical",
            "message": f"持仓亏损达 -5% 终极纪律防线，强制风险警示！现价 {current_price:.2f}，浮亏 {return_pct:.2f}%。",
            "return_pct": return_pct,
            "trigger_price": current_price,
        })
    elif return_pct <= -4.0:
        signals.append({
            "alert_type": "risk_drawdown_4",
            "severity": "high",
            "message": f"持仓亏损达 -4%，逼近终极防线！现价 {current_price:.2f}，浮亏 {return_pct:.2f}%。",
            "return_pct": return_pct,
            "trigger_price": current_price,
        })
    elif return_pct <= -3.0:
        signals.append({
            "alert_type": "risk_drawdown_3",
            "severity": "warning",
            "message": f"持仓亏损达 -3% 警戒线，进入预警！现价 {current_price:.2f}，浮亏 {return_pct:.2f}%。",
            "return_pct": return_pct,
            "trigger_price": current_price,
        })

    # 2. 固定止损（用户策略）
    if return_pct <= stop_loss_pct:
        signals.append({
            "alert_type": "stop_loss",
            "severity": "critical",
            "message": f"持仓触发固定止损！现价 {current_price:.2f}，成本 {cost_price:.2f}，浮亏 {return_pct:.2f}%（止损阈值 {stop_loss_pct:.1f}%）。",
            "return_pct": return_pct,
            "trigger_price": current_price,
        })

    # 3. 目标止盈
    if return_pct >= target_profit_pct:
        signals.append({
            "alert_type": "take_profit",
            "severity": "info",
            "message": f"持仓达到目标止盈！现价 {current_price:.2f}，成本 {cost_price:.2f}，浮盈 {return_pct:.2f}%（目标 {target_profit_pct:.1f}%）。",
            "return_pct": return_pct,
            "trigger_price": current_price,
        })

    # 4. 移动止盈
    if not is_trailing_active:
        # 首次触发：收益率 >= 移动止盈启动阈值
        if return_pct >= trailing_trigger_pct:
            signals.append({
                "alert_type": "trailing_activated",
                "severity": "info",
                "message": f"已进入移动止盈观察！现价 {current_price:.2f}，成本 {cost_price:.2f}，浮盈 {return_pct:.2f}%（触发阈值 {trailing_trigger_pct:.1f}%）。",
                "return_pct": return_pct,
                "trigger_price": current_price,
            })
            runtime_updates["is_trailing_active"] = 1
            runtime_updates["trigger_status"] = "trailing_watch"
    else:
        # 已激活移动止盈：检查从最高收益回撤
        drawdown = highest_profit_pct - return_pct
        if drawdown >= trailing_drawdown_pct:
            signals.append({
                "alert_type": "trailing_exit_warning",
                "severity": "high",
                "message": f"移动止盈回撤触发！最高收益 {highest_profit_pct:.2f}%，当前收益 {return_pct:.2f}%，回撤 {drawdown:.2f}%（阈值 {trailing_drawdown_pct:.1f}%）。",
                "return_pct": return_pct,
                "trigger_price": current_price,
            })
            runtime_updates["trigger_status"] = "exit_warning"

    # 更新 trigger_status（如果没有变化则不覆盖）
    if trigger_status == "none" and runtime_updates.get("trigger_status") is None:
        pass  # 保持 none

    return signals, runtime_updates
