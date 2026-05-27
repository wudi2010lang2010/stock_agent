from __future__ import annotations

import json


class TradePlanGenerator:
    PLAYBOOK = {
        "A": {
            "entry_type": "breakout_confirm",
            "entry_condition": "开盘后放量站稳分时均价，且板块资金继续流入",
            "entry_avoid": "高开超过5%且快速缩量回落时不追",
            "profit_ratio": 1.10,
            "profit_high_offset": 0.05,
            "profit_strategy": "第一目标止盈一半，剩余按移动止盈跟踪",
            "trailing_trigger_pct": 5.0,
            "trailing_drawdown_pct": 1.5,
            "stop_ratio": 0.96,
            "stop_condition": "跌破进场价-4%或炸板回落，板块退潮",
            "time_stop": "买入后两日未走强，降级观察",
        },
        "B": {
            "entry_type": "trend_follow",
            "entry_condition": "放量站稳关键位，板块资金持续流入",
            "entry_avoid": "缩量滞涨或板块热度退潮时不追",
            "profit_ratio": 1.10,
            "profit_high_offset": 0.05,
            "profit_strategy": "按趋势目标止盈，配合移动止盈跟踪",
            "trailing_trigger_pct": 5.0,
            "trailing_drawdown_pct": 1.5,
            "stop_ratio": 0.95,
            "stop_condition": "热度退潮、跌破均价、资金流出",
            "time_stop": "买入后两日未走强，降级观察",
        },
        "C": {
            "entry_type": "breakout_confirm",
            "entry_condition": "确认突破有效后再进场，不追第一波脉冲",
            "entry_avoid": "脉冲式拉升无跟风、缩量回落时不追",
            "profit_ratio": 1.06,
            "profit_high_offset": 0.02,
            "profit_strategy": "小目标更快兑现，到达第一目标后减仓",
            "trailing_trigger_pct": 3.0,
            "trailing_drawdown_pct": 1.0,
            "stop_ratio": 0.97,
            "stop_condition": "疑似假突破，立即退出",
            "time_stop": "持仓一日无进展则退出",
        },
        "D": {
            "entry_type": "confirm_first",
            "entry_condition": "必须满足自定义规则的二次确认信号",
            "entry_avoid": "单一信号不够明确时不进场",
            "profit_ratio": 1.08,
            "profit_high_offset": 0.03,
            "profit_strategy": "按自定义规则目标止盈",
            "trailing_trigger_pct": 4.0,
            "trailing_drawdown_pct": 1.2,
            "stop_ratio": 0.96,
            "stop_condition": "二次确认信号失效，按规则退出",
            "time_stop": "持仓两日未确认，退出观察",
        },
    }

    def generate(self, snapshots: list[dict]) -> list[dict]:
        result = []
        for s in snapshots:
            layer = s.get("layer", "A")
            ref_price = s.get("reference_price")

            if ref_price is None or ref_price <= 0:
                result.append({**s, "trade_plan_json": None})
                continue

            cfg = self.PLAYBOOK.get(layer, self.PLAYBOOK["A"])
            plan = {
                "entry": {
                    "price_zone_low": round(ref_price * 0.98, 2),
                    "price_zone_high": round(ref_price * 1.02, 2),
                    "condition": cfg["entry_condition"],
                    "avoid": cfg["entry_avoid"],
                },
                "take_profit": {
                    "target_low": round(ref_price * cfg["profit_ratio"], 2),
                    "target_high": round(ref_price * (cfg["profit_ratio"] + cfg["profit_high_offset"]), 2),
                    "strategy": cfg["profit_strategy"],
                    "trailing_trigger_pct": cfg["trailing_trigger_pct"],
                    "trailing_drawdown_pct": cfg["trailing_drawdown_pct"],
                },
                "stop_loss": {
                    "hard_stop_price": round(ref_price * cfg["stop_ratio"], 2),
                    "condition": cfg["stop_condition"],
                    "time_stop": cfg["time_stop"],
                },
            }
            result.append({**s, "trade_plan_json": json.dumps(plan, ensure_ascii=False)})

        return result
