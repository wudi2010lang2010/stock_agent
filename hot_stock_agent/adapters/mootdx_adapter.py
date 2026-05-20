"""MootdxAdapter — real-time OHLCV snapshot via mootdx (通达信). ~0.03s/stock."""
from __future__ import annotations

import pandas as pd


class MootdxAdapter:
    def __init__(self):
        self._quotes = None

    def _get_quotes(self):
        if self._quotes is None:
            try:
                from mootdx.quotes import Quotes
                self._quotes = Quotes.factory(market="std")
            except Exception:
                self._quotes = False
        return self._quotes if self._quotes is not False else None

    def fetch_bars(self, codes: list[str]) -> pd.DataFrame | None:
        q = self._get_quotes()
        if q is None:
            return None
        rows = []
        for code in codes:
            try:
                symbol = code.split(".")[0]
                df = q.bars(symbol=symbol, frequency=9, start=0, offset=1)
                if df is not None and not df.empty:
                    row = df.iloc[-1].to_dict()
                    row["ts_code"] = code
                    rows.append(row)
            except Exception:
                continue
        if not rows:
            return None
        result = pd.DataFrame(rows)
        col_map = {"vol": "vol", "volume": "vol"}
        result = result.rename(columns={k: v for k, v in col_map.items() if k in result.columns})
        return result
