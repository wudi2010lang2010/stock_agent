"""QPS 校准测试：连续调用 25 次 stk_factor_pro，检测真实速率限制"""
import sys
sys.path.insert(0, "D:/claude_project/hot_stock_agent")

import time
from utils.tushare_client import get_pro


def test_qps():
    pro = get_pro()
    trade_date = "20260507"
    # 轮换 5 只不同股票，避免单只缓存导致误判
    codes = ["000858.SZ", "600519.SH", "300750.SZ", "000001.SZ", "601318.SH"]
    fields = "ts_code,macd_dif,macd_dea,macd,kdj_k,kdj_d,kdj_j,rsi_6,rsi_12,volume_ratio,ma_bfq_250,close,open,high,low"

    results = []
    first_fail_at = None

    for i in range(25):
        code = codes[i % len(codes)]
        start = time.time()
        try:
            df = pro.stk_factor_pro(ts_code=code, trade_date=trade_date, fields=fields)
            elapsed = time.time() - start
            success = df is not None and not df.empty
            rows = len(df) if success else 0
        except Exception as e:
            elapsed = time.time() - start
            success = False
            rows = 0
            if first_fail_at is None:
                first_fail_at = i + 1

        results.append({"attempt": i + 1, "success": success, "elapsed": round(elapsed, 2), "code": code})
        status = f"OK ({rows} rows, {elapsed:.1f}s)" if success else f"FAIL ({elapsed:.1f}s)"
        print(f"  {i+1:02d}: {code} {status}")

    success_count = sum(1 for r in results if r["success"])
    max_elapsed = max(r["elapsed"] for r in results)

    print(f"\n结果: {success_count}/25 成功")
    if first_fail_at:
        print(f"首次失败: 第 {first_fail_at} 次")
    print(f"建议 LONG_WAVE: {max_elapsed * 2:.1f}s (2x 最大耗时)")

    # 如果全部成功，可以尝试更密集的调用
    if success_count == 25:
        print("25次全部成功 — 当前限流宽松，LONG_WAVE 可保持 0.8s 或更低")
    elif first_fail_at and first_fail_at > 10:
        print(f"第 {first_fail_at} 次才失败 — 限流阈值约 {first_fail_at}次/分钟")

    return results


if __name__ == "__main__":
    test_qps()
