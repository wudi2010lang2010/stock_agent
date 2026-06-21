from __future__ import annotations

import hashlib
import json
import re
import uuid
from datetime import datetime, timedelta, timezone
from typing import Optional

from hot_stock_agent.storage.sqlite_store import SQLiteStore
from hot_stock_agent.storage.duckdb_store import DuckDBStore


class ClsNewsRadarService:
    NEWS_TIMEPOINTS = ["1000", "1030", "1100", "1130", "1300", "1330", "1400", "1430"]

    SECTOR_KEYWORDS = {
        "机器人": ["机器人", "自动化", "智能制造"],
        "算力": ["算力", "AI芯片", "GPU", "数据中心"],
        "半导体": ["半导体", "芯片", "光刻", "封测"],
        "新能源": ["新能源", "光伏", "锂电", "储能", "风电"],
        "医药": ["医药", "创新药", "医疗器械"],
        "消费": ["消费", "白酒", "食品", "家电"],
        "金融": ["银行", "券商", "保险", "金融科技"],
        "房地产": ["房地产", "地产", "楼市"],
        "汽车": ["汽车", "新能源车", "智能驾驶"],
    }

    BULLISH_KW = ["大涨", "利好", "封板", "涨停", "突破", "增长", "超预期"]
    BEARISH_KW = ["下跌", "利空", "监管", "减持", "退市", "风险", "暴雷", "跌停"]

    def __init__(self, sqlite_store: SQLiteStore, duckdb_store: DuckDBStore):
        self.sqlite_store = sqlite_store
        self.duckdb_store = duckdb_store

    def run_window_analysis(self, trade_date: str, time_label: str) -> dict:
        if time_label == "0930":
            return {
                "trade_date": trade_date,
                "time_label": time_label,
                "data_status": "rejected",
                "message": "09:30 不执行财联社新闻分析，最早从 10:00 开始。",
            }

        window_start, window_end = self._compute_window(trade_date, time_label)
        generated_at = datetime.now().isoformat(timespec="seconds")

        try:
            raw_news = self._fetch_cls_news()
        except Exception as exc:
            self._write_analysis_failed(trade_date, time_label, window_start, window_end, str(exc), generated_at)
            return {
                "trade_date": trade_date,
                "time_label": time_label,
                "window_start": window_start,
                "window_end": window_end,
                "total_news": 0,
                "valid_news": 0,
                "data_status": "unavailable",
                "message": f"财联社新闻获取失败: {exc}",
            }

        windowed = [
            n for n in raw_news
            if n.get("pub_time", "") and window_start <= n["pub_time"][:16] <= window_end
        ]

        seen = set()
        deduped = []
        for n in windowed:
            h = hashlib.md5(n.get("title", "").encode()).hexdigest()
            if h not in seen:
                seen.add(h)
                deduped.append(n)

        with self.sqlite_store.get_conn() as conn:
            for n in deduped:
                conn.execute(
                    """
                    INSERT OR IGNORE INTO intraday_news_events (
                        event_id, trade_date, time_label, news_hash, title, content,
                        pub_time, source, data_status
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        f"ne_{uuid.uuid4().hex[:12]}",
                        trade_date,
                        time_label,
                        hashlib.md5(n.get("title", "").encode()).hexdigest(),
                        n.get("title", ""),
                        n.get("content", ""),
                        n.get("pub_time", ""),
                        "cls",
                        "success",
                    ),
                )

        related_sectors = self._classify_sectors(deduped)
        related_stocks = self._extract_stocks(deduped)
        sentiment = self._summarize_sentiment(deduped)

        analysis_id = f"na_{trade_date}_{time_label}_{uuid.uuid4().hex[:8]}"
        with self.sqlite_store.get_conn() as conn:
            conn.execute(
                """
                INSERT INTO intraday_news_analysis (
                    analysis_id, trade_date, time_label, window_start, window_end,
                    total_news, valid_news, related_sectors_json, related_stocks_json,
                    sentiment_summary_json, impact_notes, data_status, generated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    analysis_id,
                    trade_date,
                    time_label,
                    window_start,
                    window_end,
                    len(raw_news),
                    len(deduped),
                    json.dumps(related_sectors, ensure_ascii=False),
                    json.dumps(related_stocks, ensure_ascii=False),
                    json.dumps(sentiment, ensure_ascii=False),
                    self._build_impact_notes(deduped, related_sectors, sentiment),
                    "success",
                    generated_at,
                ),
            )

        return {
            "trade_date": trade_date,
            "time_label": time_label,
            "window_start": window_start,
            "window_end": window_end,
            "total_news": len(raw_news),
            "valid_news": len(deduped),
            "related_sectors": related_sectors,
            "related_stocks": related_stocks,
            "sentiment": sentiment,
            "data_status": "success",
        }

    def get_latest_analysis(self) -> Optional[dict]:
        with self.sqlite_store.get_conn() as conn:
            row = conn.execute(
                """
                SELECT analysis_id, trade_date, time_label, window_start, window_end,
                       total_news, valid_news, related_sectors_json, related_stocks_json,
                       sentiment_summary_json, impact_notes, data_status, generated_at
                FROM intraday_news_analysis
                ORDER BY created_at DESC
                LIMIT 1
                """
            ).fetchone()

        if not row:
            return None

        return {
            "analysis_id": row["analysis_id"],
            "trade_date": row["trade_date"],
            "time_label": row["time_label"],
            "window_start": row["window_start"],
            "window_end": row["window_end"],
            "total_news": row["total_news"],
            "valid_news": row["valid_news"],
            "related_sectors": json.loads(row["related_sectors_json"]),
            "related_stocks": json.loads(row["related_stocks_json"]),
            "sentiment": json.loads(row["sentiment_summary_json"]),
            "impact_notes": row["impact_notes"],
            "data_status": row["data_status"],
            "generated_at": row["generated_at"],
        }

    def _write_analysis_failed(self, trade_date, time_label, window_start, window_end, error, generated_at):
        analysis_id = f"na_{trade_date}_{time_label}_{uuid.uuid4().hex[:8]}"
        try:
            with self.sqlite_store.get_conn() as conn:
                conn.execute(
                    """
                    INSERT INTO intraday_news_analysis (
                        analysis_id, trade_date, time_label, window_start, window_end,
                        total_news, valid_news, related_sectors_json, related_stocks_json,
                        sentiment_summary_json, impact_notes, data_status, generated_at
                    ) VALUES (?, ?, ?, ?, ?, 0, 0, '[]', '[]', '{}', ?, 'unavailable', ?)
                    """,
                    (analysis_id, trade_date, time_label, window_start, window_end,
                     f"获取失败: {error}", generated_at),
                )
        except Exception:
            pass

    @staticmethod
    def _compute_window(trade_date: str, time_label: str) -> tuple[str, str]:
        y, m, d = int(trade_date[:4]), int(trade_date[4:6]), int(trade_date[6:8])
        h = int(time_label[:2])
        mi = int(time_label[2:])
        end_dt = datetime(y, m, d, h, mi)
        start_dt = end_dt - timedelta(minutes=30)
        return start_dt.strftime("%Y-%m-%d %H:%M"), end_dt.strftime("%Y-%m-%d %H:%M")

    def _fetch_cls_news(self) -> list[dict]:
        import requests

        response = requests.get(
            "https://www.cls.cn/nodeapi/telegraphList",
            headers={
                "User-Agent": (
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/114.0.0.0 Safari/537.36"
                )
            },
            timeout=(3.05, 8),
        )
        response.raise_for_status()
        records = response.json().get("data", {}).get("roll_data", [])
        return [
            {
                "title": str(r.get("title", "")),
                "content": str(r.get("content", "")),
                "pub_time": datetime.fromtimestamp(
                    int(r["ctime"]),
                    tz=timezone(timedelta(hours=8)),
                ).strftime("%Y-%m-%d %H:%M:%S"),
            }
            for r in records
            if r.get("ctime") is not None
        ]

    @staticmethod
    def _classify_sectors(news: list[dict]) -> list[dict]:
        matches = []
        for sector, keywords in ClsNewsRadarService.SECTOR_KEYWORDS.items():
            count = sum(1 for n in news for kw in keywords if kw in str(n.get("title", "")))
            if count > 0:
                matches.append({"sector": sector, "news_count": count})
        return sorted(matches, key=lambda x: x["news_count"], reverse=True)

    def _extract_stocks(self, news: list[dict]) -> list[dict]:
        basics: list[tuple[str, str]] = []
        if self.duckdb_store is not None:
            try:
                with self.duckdb_store.get_conn(write_mode=False) as conn:
                    basics = [
                        (str(row[0]), str(row[1] or ""))
                        for row in conn.execute("SELECT code, name FROM stock_basic").fetchall()
                    ]
            except Exception:
                basics = []

        by_number = {code[:6]: (code, name) for code, name in basics}
        matches: dict[str, dict] = {}
        for item in news:
            text = f"{item.get('title', '')} {item.get('content', '')}"
            for number in re.findall(r"(?<!\d)(\d{6})(?!\d)", text):
                code, name = by_number.get(number, (self._infer_ts_code(number), ""))
                self._record_stock_match(matches, code, name, "code")
            for code, name in basics:
                if len(name) >= 2 and name in text:
                    self._record_stock_match(matches, code, name, "name")

        return [
            {
                "code": item["code"],
                "name": item["name"],
                "matched_by": sorted(item["matched_by"]),
            }
            for item in sorted(matches.values(), key=lambda value: value["code"])
        ]

    @staticmethod
    def _infer_ts_code(number: str) -> str:
        if number.startswith(("6", "9")):
            return f"{number}.SH"
        if number.startswith(("4", "8")):
            return f"{number}.BJ"
        return f"{number}.SZ"

    @staticmethod
    def _record_stock_match(matches: dict, code: str, name: str, matched_by: str) -> None:
        current = matches.setdefault(code, {"code": code, "name": name, "matched_by": set()})
        if name and not current["name"]:
            current["name"] = name
        current["matched_by"].add(matched_by)

    @staticmethod
    def _summarize_sentiment(news: list[dict]) -> dict:
        bullish = sum(1 for n in news for kw in ClsNewsRadarService.BULLISH_KW if kw in str(n.get("title", "")))
        bearish = sum(1 for n in news for kw in ClsNewsRadarService.BEARISH_KW if kw in str(n.get("title", "")))
        neutral = len(news) - bullish - bearish
        return {"bullish": bullish, "bearish": bearish, "neutral": max(neutral, 0)}

    @staticmethod
    def _build_impact_notes(news, sectors, sentiment) -> str:
        lines = [f"财联社新闻摘要：有效新闻 {len(news)} 条"]
        if sectors:
            top = sectors[:3]
            lines.append("关联板块: " + ", ".join(f"{s['sector']}({s['news_count']})" for s in top))
        if sentiment:
            lines.append(f"情绪: 利好 {sentiment.get('bullish', 0)}, 利空 {sentiment.get('bearish', 0)}, 中性 {sentiment.get('neutral', 0)}")
        return "\n".join(lines)
