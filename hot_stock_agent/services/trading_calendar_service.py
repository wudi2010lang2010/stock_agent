from __future__ import annotations

from datetime import datetime
from typing import Optional

from hot_stock_agent.storage.sqlite_store import SQLiteStore


class TradingCalendarService:
    DEFAULT_EXCHANGE = "SSE"

    def __init__(self, sqlite_store: SQLiteStore):
        self.sqlite_store = sqlite_store

    @staticmethod
    def _normalize_date(cal_date: str) -> str:
        text = str(cal_date).strip()
        if len(text) == 10 and "-" in text:
            return text.replace("-", "")
        if len(text) != 8 or not text.isdigit():
            raise ValueError(f"交易日期格式错误: {cal_date}")
        return text

    @staticmethod
    def _display_date(cal_date: Optional[str]) -> Optional[str]:
        if not cal_date:
            return None
        return f"{cal_date[:4]}-{cal_date[4:6]}-{cal_date[6:]}"

    def next_trade_day(self, cal_date: str) -> Optional[str]:
        cal_date = self._normalize_date(cal_date)
        with self.sqlite_store.get_conn() as conn:
            row = conn.execute(
                """
                SELECT cal_date
                FROM trade_calendar
                WHERE cal_date > ? AND is_open = 1
                ORDER BY cal_date ASC
                LIMIT 1
                """,
                (cal_date,),
            ).fetchone()
        return row["cal_date"] if row else None

    def get_day_status(self, cal_date: Optional[str] = None) -> dict:
        cal_date = self._normalize_date(cal_date or datetime.now().strftime("%Y%m%d"))
        with self.sqlite_store.get_conn() as conn:
            row = conn.execute(
                """
                SELECT is_open
                FROM trade_calendar
                WHERE cal_date = ?
                ORDER BY CASE WHEN exchange = ? THEN 0 ELSE 1 END
                LIMIT 1
                """,
                (cal_date, self.DEFAULT_EXCHANGE),
            ).fetchone()
            total = conn.execute("SELECT COUNT(*) FROM trade_calendar").fetchone()[0]

        next_day = self.next_trade_day(cal_date)
        if row is None:
            reason = "交易日历不可用，自动调度已保护性暂停。"
            return {
                "cal_date": cal_date,
                "cal_date_display": self._display_date(cal_date),
                "is_open": None,
                "status": "unknown",
                "reason": reason,
                "next_trade_date": next_day,
                "next_trade_date_display": self._display_date(next_day),
                "data_status": "empty" if total == 0 else "missing",
                "auto_run_allowed": False,
                "manual_run_allowed": True,
                "manual_warning": "交易日历不可用，本次仅用于调试或复盘，不代表盘中实时决策。",
            }

        is_open = int(row["is_open"]) == 1
        if is_open:
            return {
                "cal_date": cal_date,
                "cal_date_display": self._display_date(cal_date),
                "is_open": True,
                "status": "open",
                "reason": "今日开市",
                "next_trade_date": next_day,
                "next_trade_date_display": self._display_date(next_day),
                "data_status": "success",
                "auto_run_allowed": True,
                "manual_run_allowed": True,
                "manual_warning": None,
            }

        return {
            "cal_date": cal_date,
            "cal_date_display": self._display_date(cal_date),
            "is_open": False,
            "status": "closed",
            "reason": "今日休市",
            "next_trade_date": next_day,
            "next_trade_date_display": self._display_date(next_day),
            "data_status": "success",
            "auto_run_allowed": False,
            "manual_run_allowed": True,
            "manual_warning": "今日休市，本次仅用于调试或复盘，不代表盘中实时决策。",
        }

    def is_auto_run_allowed(self, cal_date: Optional[str] = None) -> bool:
        return self.get_day_status(cal_date)["auto_run_allowed"] is True

    def build_manual_warning(self, cal_date: Optional[str] = None) -> Optional[str]:
        return self.get_day_status(cal_date)["manual_warning"]

    def sync_calendar(self, start_date: str, end_date: str, pro=None, source: str = "tushare") -> dict:
        start_date = self._normalize_date(start_date)
        end_date = self._normalize_date(end_date)
        if start_date > end_date:
            raise ValueError("开始日期不能晚于结束日期")
        if pro is None:
            from hot_stock_agent.utils.tushare_client import get_pro
            pro = get_pro()

        df = pro.trade_cal(exchange="", start_date=start_date, end_date=end_date)
        rows = []
        if df is not None and not df.empty:
            for item in df.to_dict(orient="records"):
                rows.append((
                    str(item.get("exchange") or self.DEFAULT_EXCHANGE),
                    self._normalize_date(str(item["cal_date"])),
                    int(item["is_open"]),
                ))

        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        with self.sqlite_store.get_conn() as conn:
            conn.executemany(
                """
                INSERT OR REPLACE INTO trade_calendar(exchange, cal_date, is_open)
                VALUES (?, ?, ?)
                """,
                rows,
            )
            settings = {
                "trade_calendar_last_sync_at": now_str,
                "trade_calendar_start_date": start_date,
                "trade_calendar_end_date": end_date,
                "trade_calendar_source": source,
            }
            conn.executemany(
                "INSERT OR REPLACE INTO app_settings(key, value) VALUES (?, ?)",
                list(settings.items()),
            )

        return {
            "status": "success",
            "rows": len(rows),
            "start_date": start_date,
            "end_date": end_date,
            "source": source,
            "updated_at": now_str,
        }

    def upsert_calendar_df(self, df, start_date: str, end_date: str, source: str = "tushare") -> dict:
        start_date = self._normalize_date(start_date)
        end_date = self._normalize_date(end_date)
        rows = []
        if df is not None and not df.empty:
            for item in df.to_dict(orient="records"):
                rows.append((
                    str(item.get("exchange") or self.DEFAULT_EXCHANGE),
                    self._normalize_date(str(item["cal_date"])),
                    int(item["is_open"]),
                ))

        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        with self.sqlite_store.get_conn() as conn:
            conn.executemany(
                """
                INSERT OR REPLACE INTO trade_calendar(exchange, cal_date, is_open)
                VALUES (?, ?, ?)
                """,
                rows,
            )
            settings = {
                "trade_calendar_last_sync_at": now_str,
                "trade_calendar_start_date": start_date,
                "trade_calendar_end_date": end_date,
                "trade_calendar_source": source,
            }
            conn.executemany(
                "INSERT OR REPLACE INTO app_settings(key, value) VALUES (?, ?)",
                list(settings.items()),
            )

        return {
            "status": "success",
            "rows": len(rows),
            "start_date": start_date,
            "end_date": end_date,
            "source": source,
            "updated_at": now_str,
        }
