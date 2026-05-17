"""回测脚本：对多天数据跑 pre_market + review，统计热榜重合率 + 涨幅正向率"""
import sys
from pathlib import Path
PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

import argparse
import json
from datetime import datetime


def main():
    parser = argparse.ArgumentParser(description="回测验证")
    parser.add_argument("--dates", type=str, required=True,
                       help="逗号分隔日期 YYYYMMDD (如 20260505,20260506,20260507)")
    parser.add_argument("--skip-premarket", action="store_true",
                       help="跳过高频 API 采集（已有 top20_claude.json 时使用）")
    args = parser.parse_args()

    dates = [d.strip() for d in args.dates.split(",")]
    results = []

    for date in dates:
        print(f"\n{'='*50}")
        print(f"回测日期: {date}")
        print(f"{'='*50}")

        if not args.skip_premarket:
            # 跑盘前预测
            import subprocess
            cmd = f"python hot_stock_agent/main.py --mode pre_market --date {date}"
            result = subprocess.run(cmd, shell=True, cwd=str(PROJECT_ROOT),
                                   capture_output=True, text=True)
            print(result.stdout[-500:] if len(result.stdout) > 500 else result.stdout)
            if result.returncode != 0:
                print(f"⚠ pre_market 失败: {result.stderr[-200:]}")
                continue

        # 跑复盘
        from hot_stock_agent.config import settings
        from hot_stock_agent.utils import tushare_client as tc
        from hot_stock_agent.utils.state_manager import save_review, update_cycle
        from hot_stock_agent.utils.formatters import load_json

        report_dir = settings.REPORTS_DIR / date
        claude_path = report_dir / "top20_claude.json"

        if not claude_path.exists():
            print(f"  跳过复盘: {claude_path} 不存在")
            continue

        with open(claude_path, "r", encoding="utf-8") as f:
            data = json.load(f)

        predictions = data.get("predictions", [])[:10]
        top10_codes = [p["ts_code"] for p in predictions]

        # 获取次日实际收盘
        from hot_stock_agent.utils.date_utils import get_prev_trade_date
        next_date = get_prev_trade_date(date, -1)  # +1 day
        daily_df = tc.get_daily(next_date, top10_codes)
        daily_map = {}
        if daily_df is not None and not daily_df.empty:
            daily_map = daily_df.set_index("ts_code")["pct_chg"].to_dict()

        # 获取次日热榜
        ths_hot_codes = set()
        dc_hot_codes = set()
        try:
            ths_df = tc.get_ths_hot(next_date)
            if ths_df is not None and not ths_df.empty:
                ths_hot_codes = set(ths_df[ths_df["rank"] <= 20]["ts_code"].tolist())
        except Exception:
            pass
        try:
            dc_df = tc.get_dc_hot(next_date)
            if dc_df is not None and not dc_df.empty:
                dc_hot_codes = set(dc_df[dc_df["rank"] <= 20]["ts_code"].tolist())
        except Exception:
            pass

        # 计算双轨指标
        top10_set = set(top10_codes)
        hot_overlap = len(top10_set & (ths_hot_codes | dc_hot_codes))

        positive_count = 0
        confirmed = []
        falsified = []
        for p in predictions:
            code = p["ts_code"]
            pct = daily_map.get(code)
            if pct is None:
                continue
            if pct > 0:
                positive_count += 1
                confirmed.append({
                    "ts_code": code, "name": p.get("name", ""),
                    "actual_pct": round(float(pct), 2), "match": True
                })
            else:
                falsified.append({
                    "ts_code": code, "name": p.get("name", ""),
                    "actual_pct": round(float(pct), 2), "fail_reason": "收盘下跌"
                })

        hot_rate = hot_overlap / max(len(top10_codes), 1)
        pos_rate = positive_count / max(len(predictions), 1)

        results.append({
            "date": date,
            "hot_overlap": f"{hot_overlap}/{len(top10_codes)}",
            "hot_rate": round(hot_rate, 2),
            "positive_rate": round(pos_rate, 2),
            "top10": top10_codes,
        })

        print(f"  热榜重合: {hot_overlap}/{len(top10_codes)} ({hot_rate:.0%})")
        print(f"  涨幅正向: {positive_count}/{len(predictions)} ({pos_rate:.0%})")

        # 保存复盘
        save_review(date, confirmed, falsified, [], pos_rate, {
            "hot_overlap": hot_overlap,
            "hot_overlap_rate": round(hot_rate, 3),
            "top10_positive_rate": round(pos_rate, 3),
        })

    # 汇总
    print(f"\n{'='*50}")
    print("回测汇总")
    print(f"{'='*50}")
    print(f"{'日期':<12} {'热榜重合率':>10} {'涨幅正向率':>10}")
    print("-" * 34)
    avg_hot = 0
    avg_pos = 0
    for r in results:
        print(f"{r['date']:<12} {r['hot_rate']:>10.0%} {r['positive_rate']:>10.0%}")
        avg_hot += r["hot_rate"]
        avg_pos += r["positive_rate"]
    if results:
        avg_hot /= len(results)
        avg_pos /= len(results)
        print("-" * 34)
        print(f"{'平均':<12} {avg_hot:>10.0%} {avg_pos:>10.0%}")
        print(f"\n目标: 热榜重合 ≥ 40% | 涨幅正向 ≥ 60%")
        print(f"达标: 热榜 {'✅' if avg_hot >= 0.4 else '❌'} | 涨幅 {'✅' if avg_pos >= 0.6 else '❌'}")


if __name__ == "__main__":
    main()
