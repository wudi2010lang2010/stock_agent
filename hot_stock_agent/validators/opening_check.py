"""9:35 开盘快照校验：确认/证伪盘前预测"""
from typing import List
from ..config import settings
from ..utils import tushare_client as tc
from rich.console import Console
from rich.table import Table

console = Console()


def run_opening_check(top20_codes: List[str], trade_date: str) -> dict:
    """开盘快照校验：rt_idx_k + rt_k + stk_mins"""

    sh_state = "N/A"
    try:
        sh = tc.safe_call(tc.get_pro().index_daily, ts_code="000001.SH", trade_date=trade_date)
        if sh is not None and not sh.empty:
            sh_pct = float(sh.iloc[0].get("pct_chg", 0))
            sh_state = f"上证 {sh_pct:+.2f}%"
    except Exception:
        pass

    rt_data = {}
    try:
        code_str = ",".join(top20_codes)
        rt_df = tc.safe_call(tc.get_pro().rt_k, ts_code=code_str)
        if rt_df is not None and not rt_df.empty:
            for _, row in rt_df.iterrows():
                rt_data[row["ts_code"]] = row.to_dict()
    except Exception as e:
        console.print(f"[yellow]rt_k 获取失败: {e}[/yellow]")

    mins_data = {}
    try:
        mins_data = tc.get_stk_mins_batch(top20_codes, trade_date)
    except Exception as e:
        console.print(f"[yellow]stk_mins 获取失败: {e}[/yellow]")

    results = []
    for code in top20_codes:
        rt = rt_data.get(code, {})
        close = float(rt.get("price", 0)) if "price" in rt else float(rt.get("close", 0))
        pre_close = float(rt.get("pre_close", 0))

        if close == 0 or pre_close == 0:
            results.append({"ts_code": code, "verdict": "⚪ 无成交", "detail": "待确认"})
            continue

        pct_chg = (close - pre_close) / pre_close * 100
        vol = float(rt.get("vol", 0))
        amount = float(rt.get("amount", 0))
        volume_ok = vol > 0 and amount > 0

        if pct_chg > settings.OPENING_STRONG_PCT * 100 and volume_ok:
            verdict = "🟢 强势确认"
            detail = f"涨幅 {pct_chg:+.1f}%，开盘抢筹"
        elif pct_chg > settings.OPENING_FAKE_PCT * 100 and not volume_ok:
            verdict = "🟣 虚假强势"
            detail = f"高开 {pct_chg:+.1f}% 但无量，诱多嫌疑"
        elif pct_chg < settings.OPENING_WEAK_PCT * 100:
            verdict = "🔴 逻辑证伪"
            detail = f"低开 {pct_chg:+.1f}%，触发拦截"
        else:
            verdict = "🟡 待观察"
            detail = f"平开/小幅高开 {pct_chg:+.1f}%，方向未明"

        results.append({"ts_code": code, "verdict": verdict, "detail": detail, "pct_chg": round(pct_chg, 2)})

    console.print(f"\n[bold]TCS - 9:35 开盘校验简报[/bold]")
    console.print(f"市场开局：{sh_state}")

    table = Table(box=None, padding=(0, 1))
    table.add_column("判定", style="bold")
    table.add_column("代码")
    table.add_column("细节")
    for r in results:
        table.add_row(r["verdict"], r["ts_code"], r["detail"])
    console.print(table)

    return {"market_state": sh_state, "results": results, "mins_data": mins_data}
