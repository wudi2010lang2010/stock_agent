"""查看最新预测结果"""
import sys
from pathlib import Path
PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

import json
from datetime import datetime
from hot_stock_agent.config import settings


def main():
    reports_dir = settings.REPORTS_DIR
    if not reports_dir.exists():
        print("暂无报告")
        return

    # 找最新日期的报告
    dirs = sorted([d for d in reports_dir.iterdir() if d.is_dir()], reverse=True)
    if not dirs:
        print("暂无报告")
        return

    latest = dirs[0]
    claude_path = latest / "top20_claude.json"
    if not claude_path.exists():
        print(f"报告不完整: {claude_path}")
        return

    with open(claude_path, "r", encoding="utf-8") as f:
        data = json.load(f)

    mc = data.get("market_context", {})
    print(f"\n{'='*60}")
    print(f"  A股热门股 Top 10 预测")
    print(f"  数据日期: {data.get('reference_date')}  模式: {data.get('mode')}  周期: {data.get('cycle')}")
    print(f"  市场: {mc.get('sentiment')}  涨跌比: {mc.get('up_down_ratio')}  强势板块: {mc.get('top_sector_name')}({mc.get('top_sector_pct')}%)")
    print(f"{'='*60}")

    predictions = data.get("predictions", [])[:10]
    if not predictions:
        print("  无预测数据")
        return

    print(f"\n  {'#':<3} {'代码':<12} {'名称':<8} {'总分':>5} {'热度':>5} {'资金':>5} {'技术':>5} {'题材':>5} {'机构':>5} {'风险':<6}")
    print(f"  {'-'*3} {'-'*12} {'-'*8} {'-'*5} {'-'*5} {'-'*5} {'-'*5} {'-'*5} {'-'*5} {'-'*6}")

    for p in predictions:
        dims = p.get("dimensions", {})
        print(f"  {p.get('rank', '?'):<3} {p['ts_code']:<12} {p.get('name', ''):<8} "
              f"{p.get('total_score', 0):>5.1f} "
              f"{dims.get('popularity', 0):>5.0f} {dims.get('capital_flow', 0):>5.0f} "
              f"{dims.get('technical', 0):>5.0f} {dims.get('concept', 0):>5.0f} "
              f"{dims.get('institutional', 0):>5.0f} "
              f"{p.get('risk_level', ''):<6}")

    print(f"\n  --- 核心理由 ---")
    for p in predictions[:5]:
        print(f"  #{p.get('rank')} {p.get('ts_code')} {p.get('name')}: {p.get('reason_short') or '(数据不足)'}")

    # 检查是否还有开盘校验和盘中快照
    for extra_name, extra_label in [("opening_check.json", "开盘校验"), ("review.md", "复盘")]:
        extra_path = latest / extra_name
        if extra_path.exists():
            print(f"\n  [{extra_label}] {extra_path}")

    print(f"\n  完整报告: {latest}\n")


if __name__ == "__main__":
    main()
