from __future__ import annotations

import hashlib
import json
import uuid
from datetime import datetime, timedelta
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
        import akshare as ak
        df = ak.stock_info_global_cls()
        if df is None or df.empty:
            return []
        records = df.to_dict(orient="records")
        return [
            {
                "title": str(r.get("title", r.get("标题", ""))),
                "content": str(r.get("content", r.get("内容", ""))),
                "pub_time": str(r.get("datetime", r.get("time", r.get("发布时间", "")))),
            }
            for r in records
        ]

    @staticmethod
    def _classify_sectors(news: list[dict]) -> list[dict]:
        matches = []
        for sector, keywords in ClsNewsRadarService.SECTOR_KEYWORDS.items():
            count = sum(1 for n in news for kw in keywords if kw in str(n.get("title", "")))
            if count > 0:
                matches.append({"sector": sector, "news_count": count})
        return sorted(matches, key=lambda x: x["news_count"], reverse=True)

    @staticmethod
    def _extract_stocks(news: list[dict]) -> list[dict]:
        return []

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
