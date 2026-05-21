"""V3.19 rotation radar — observation-only theme rotation view."""
from __future__ import annotations


def build_rotation_radar(
    theme_radar: dict,
    turnover_context: dict,
    market_permission: str = "",
    mode: str = "pre_market",
) -> dict:
    forbidden_actions = [
        "主线未确认时不追高",
        "高位后排加速板不参与",
        "泛化标签不能作为买入理由",
    ]
    warnings = ["切换候选只代表观察方向，不代表开仓信号"]
    candidates = []

    if theme_radar.get("theme_status") == "主线未确认":
        return {
            "rotation_status": "主线未确认，暂不推演进攻切换",
            "rotation_candidates": [],
            "forbidden_actions": forbidden_actions,
            "warnings": warnings,
            "mode": mode,
        }

    if turnover_context.get("conclusion") == "高低切倾向":
        base_theme = _first_theme_name(theme_radar)
        candidates.append({
            "type": "同主线高低切",
            "from_theme": f"{base_theme}高位核心",
            "to_theme": f"{base_theme}低位补涨",
            "confidence": "中",
            "observe_conditions": [
                "低位分支成交额进入板块前列",
                "10:30 前至少 2 只同题材红盘承接",
                "高位核心不出现放量跌停或大幅杀跌",
            ],
            "fail_conditions": [
                "低位分支冲高回落",
                "板块内无涨停扩散",
            ],
        })

    status = "存在切换迹象" if candidates else "暂无明确切换迹象"
    if market_permission and market_permission != "可进攻":
        warnings.append(f"市场许可为{market_permission}，切换方向只观察不追高")

    return {
        "rotation_status": status,
        "rotation_candidates": candidates,
        "forbidden_actions": forbidden_actions,
        "warnings": warnings,
        "mode": mode,
    }


def _first_theme_name(theme_radar: dict) -> str:
    candidates = theme_radar.get("theme_candidates") or []
    if not candidates:
        return "候选主线"
    return candidates[0].get("theme_name") or "候选主线"
