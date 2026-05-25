"""ExitStrategyService — 持仓离场策略的创建、查询、更新、运行态管理。

所有函数都接收 sqlite3.Connection 作为第一个参数，由调用方管理事务生命周期。
"""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Optional


def _strategy_id() -> str:
    return f"es_{uuid.uuid4().hex[:12]}"


_DEFAULT_STOP_LOSS_PCT = -5.0
_DEFAULT_TARGET_PROFIT_PCT = 10.0
_DEFAULT_TRAILING_TRIGGER_PCT = 5.0
_DEFAULT_TRAILING_DRAWDOWN_PCT = 1.5


def ensure_exit_strategy_for_position(conn, position_id: str, defaults: Optional[dict] = None) -> dict:
    """确保持仓已有关联的离场策略。幂等：已存在则直接返回。

    Args:
        conn: SQLite connection (row_factory=sqlite3.Row).
        position_id: 持仓 ID。
        defaults: 可选，覆盖默认值的字典：
            stop_loss_pct, target_profit_pct, trailing_trigger_pct,
            trailing_drawdown_pct, hard_exit_conditions.

    Returns:
        当前离场策略的 dict。
    """
    existing = conn.execute(
        "SELECT * FROM exit_strategies WHERE position_id = ?", (position_id,)
    ).fetchone()
    if existing:
        return dict(existing)

    d = defaults or {}
    strategy_id = _strategy_id()
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    conn.execute(
        """
        INSERT INTO exit_strategies (
            strategy_id, position_id,
            stop_loss_pct, target_profit_pct,
            trailing_trigger_pct, trailing_drawdown_pct,
            is_trailing_active, highest_price_since_open, highest_profit_pct,
            trigger_status, hard_exit_conditions,
            created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, 0, NULL, 0.0, 'none', ?, ?, ?)
        """,
        (
            strategy_id,
            position_id,
            d.get("stop_loss_pct", _DEFAULT_STOP_LOSS_PCT),
            d.get("target_profit_pct", _DEFAULT_TARGET_PROFIT_PCT),
            d.get("trailing_trigger_pct", _DEFAULT_TRAILING_TRIGGER_PCT),
            d.get("trailing_drawdown_pct", _DEFAULT_TRAILING_DRAWDOWN_PCT),
            d.get("hard_exit_conditions"),
            now,
            now,
        ),
    )
    row = conn.execute(
        "SELECT * FROM exit_strategies WHERE position_id = ?", (position_id,)
    ).fetchone()
    return dict(row)


def get_exit_strategy(conn, position_id: str) -> Optional[dict]:
    """查询持仓的离场策略，不存在返回 None。"""
    row = conn.execute(
        "SELECT * FROM exit_strategies WHERE position_id = ?", (position_id,)
    ).fetchone()
    return dict(row) if row else None


def update_exit_strategy(conn, position_id: str, payload: dict) -> Optional[dict]:
    """更新持仓的离场策略（用户手动调整）。只更新 payload 中存在的键。

    Args:
        conn: SQLite connection.
        position_id: 持仓 ID。
        payload: 可包含 stop_loss_pct, target_profit_pct, trailing_trigger_pct,
                 trailing_drawdown_pct, hard_exit_conditions。

    Returns:
        更新后的策略 dict，策略不存在返回 None。
    """
    existing = conn.execute(
        "SELECT * FROM exit_strategies WHERE position_id = ?", (position_id,)
    ).fetchone()
    if not existing:
        return None

    allowed_keys = {
        "stop_loss_pct", "target_profit_pct",
        "trailing_trigger_pct", "trailing_drawdown_pct",
        "hard_exit_conditions",
    }
    updates = {k: v for k, v in payload.items() if k in allowed_keys and v is not None}
    if not updates:
        return dict(existing)

    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    updates["updated_at"] = now
    set_clause = ", ".join(f"{k} = ?" for k in updates)
    values = list(updates.values()) + [position_id]
    conn.execute(
        f"UPDATE exit_strategies SET {set_clause} WHERE position_id = ?", values
    )
    row = conn.execute(
        "SELECT * FROM exit_strategies WHERE position_id = ?", (position_id,)
    ).fetchone()
    return dict(row)


def update_exit_strategy_runtime_state(conn, position_id: str, updates: dict) -> Optional[dict]:
    """更新离场策略的运行态字段（盯盘服务调用，用户不可见）。

    允许字段: is_trailing_active, highest_price_since_open, highest_profit_pct,
              trigger_status, triggered_at.

    Returns:
        更新后的策略 dict，策略不存在返回 None。
    """
    existing = conn.execute(
        "SELECT * FROM exit_strategies WHERE position_id = ?", (position_id,)
    ).fetchone()
    if not existing:
        return None

    allowed_keys = {
        "is_trailing_active", "highest_price_since_open",
        "highest_profit_pct", "trigger_status", "triggered_at",
    }
    updates = {k: v for k, v in updates.items() if k in allowed_keys and v is not None}
    if not updates:
        return dict(existing)

    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    updates["updated_at"] = now
    set_clause = ", ".join(f"{k} = ?" for k in updates)
    values = list(updates.values()) + [position_id]
    conn.execute(
        f"UPDATE exit_strategies SET {set_clause} WHERE position_id = ?", values
    )
    row = conn.execute(
        "SELECT * FROM exit_strategies WHERE position_id = ?", (position_id,)
    ).fetchone()
    return dict(row)
