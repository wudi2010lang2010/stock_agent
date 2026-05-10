"""QPS 校准测试：连续调用 5 次 stk_factor_pro，检测是否限流"""
import sys
sys.path.insert(0, "D:/claude_project/hot_stock_agent")

import time
from utils.tushare_client import get_pro, safe_call


def test_qps():
    pro = get_pro()
    code = "000858.SZ"
    trade_date = "20260507"

    results = []
    for i in range(5):
        start = time.time()
        df = safe_call(pro.stk_factor_pro,
                       ts_code=code, trade_date=trade_date,
                       fields="ts_code,macd_dif,macd_dea,macd,kdj_k,kdj_d,kdj_j,"
                              "rsi_6,rsi_12,volume_ratio,ma_bfq_250,close,open,high,low")
        elapsed = time.time() - start
        success = df is not None and not df.empty
        results.append({"attempt": i+1, "success": success, "elapsed": round(elapsed, 2)})
        print(f"  第 {i+1} 次: {'OK' if success else 'EMPTY/FAIL'} ({elapsed:.1f}s)")

    print(f"\n结果: {sum(1 for r in results if r['success'])}/5 成功")
    print(f"建议 LONG_WAVE: {max(r['elapsed'] for r in results) * 2:.1f}s (2x 最大耗时)")
    return results


if __name__ == "__main__":
    test_qps()
