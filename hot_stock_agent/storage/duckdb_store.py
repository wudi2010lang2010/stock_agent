"""DuckDB store — per-db_path connections with threading write serialization."""
from __future__ import annotations

import os
import time
import threading
import contextlib
import duckdb


class DuckDBLockError(Exception):
    pass


class TooManyRetriesError(Exception):
    pass


# Module-level locks keyed by db_path — thread-safe write serialization
_write_locks: dict[str, threading.Lock] = {}
_write_locks_lock = threading.Lock()


def _get_write_lock(db_path: str) -> threading.Lock:
    with _write_locks_lock:
        if db_path not in _write_locks:
            _write_locks[db_path] = threading.Lock()
        return _write_locks[db_path]


class DuckDBStore:
    """Stores db_path, does NOT hold a long-lived connection.
    get_conn(write_mode) acquires/releases lock and connection per context."""

    def __init__(self, db_path: str):
        self.db_path = db_path
        os.makedirs(os.path.dirname(os.path.abspath(db_path)), exist_ok=True)
        self._write_lock = _get_write_lock(db_path)

    @property
    def has_write_lock(self) -> bool:
        return self._write_lock.locked()

    @contextlib.contextmanager
    def get_conn(self, write_mode: bool = False, max_retries: int = 5, retry_delay: float = 2.0):
        """Context manager: acquire lock (if write), open connection, yield, close.
        Retries duckdb.connect() on IOError (e.g. git.exe file handle contention)."""
        locked = False
        if write_mode:
            self._write_lock.acquire()
            locked = True

        try:
            # 读模式前置检查：文件不存在时直接抛 FileNotFoundError，不进重试循环
            if not write_mode and not os.path.exists(self.db_path):
                raise FileNotFoundError(
                    f"DuckDB {self.db_path} 不存在，读模式需要已有库"
                )

            last_error = None
            for attempt in range(1, max_retries + 1):
                try:
                    if write_mode:
                        conn = duckdb.connect(self.db_path, read_only=False)
                        self._ensure_tables(conn)
                    else:
                        conn = duckdb.connect(self.db_path, read_only=True)
                    try:
                        yield conn
                    finally:
                        try:
                            conn.close()
                        except Exception:
                            pass
                    return
                except (duckdb.IOException, OSError) as e:
                    last_error = e
                    if attempt < max_retries:
                        time.sleep(retry_delay)
                    else:
                        raise TooManyRetriesError(
                            f"DuckDB 连接失败（重试 {max_retries} 次）: {e}"
                        ) from e
        finally:
            if locked:
                try:
                    self._write_lock.release()
                except Exception:
                    pass

    def _ensure_tables(self, conn):
        """Create tables if absent. Only called in write mode."""
        conn.execute("""
            CREATE TABLE IF NOT EXISTS daily_quotes (
                code VARCHAR, trade_date VARCHAR,
                open DOUBLE, high DOUBLE, low DOUBLE, close DOUBLE,
                pre_close DOUBLE, change DOUBLE, pct_chg DOUBLE,
                vol DOUBLE, amount DOUBLE,
                open_qfq DOUBLE, high_qfq DOUBLE, low_qfq DOUBLE, close_qfq DOUBLE,
                PRIMARY KEY (code, trade_date)
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS stock_basic (
                code VARCHAR PRIMARY KEY, name VARCHAR, area VARCHAR, industry VARCHAR,
                list_date VARCHAR
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS daily_basic (
                code VARCHAR, trade_date VARCHAR,
                turnover_rate DOUBLE, pe DOUBLE, pb DOUBLE,
                total_share DOUBLE, float_share DOUBLE,
                total_mv DOUBLE, circ_mv DOUBLE,
                PRIMARY KEY (code, trade_date)
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS adj_factors (
                code VARCHAR, trade_date VARCHAR, adj_factor DOUBLE,
                PRIMARY KEY (code, trade_date)
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS strategy_snapshots (
                snapshot_id VARCHAR PRIMARY KEY, run_id VARCHAR, trade_date VARCHAR,
                rank INTEGER, candidate_bucket VARCHAR, code VARCHAR, name VARCHAR,
                layer VARCHAR, total_score DOUBLE, first_score DOUBLE,
                score_details_json VARCHAR, theme VARCHAR, sector VARCHAR,
                buy_trigger_condition VARCHAR, trading_strategy_json VARCHAR,
                reference_price DOUBLE, reference_price_source VARCHAR,
                reference_price_time VARCHAR, created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS strategy_outcomes (
                snapshot_id VARCHAR PRIMARY KEY, code VARCHAR,
                pnl_1d DOUBLE, pnl_3d DOUBLE, pnl_5d DOUBLE, pnl_10d DOUBLE,
                status_1d VARCHAR, status_3d VARCHAR, status_5d VARCHAR, status_10d VARCHAR,
                realized_return DOUBLE, notes VARCHAR, updated_at VARCHAR
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS limit_prices (
                code VARCHAR, trade_date VARCHAR,
                up_limit DOUBLE, down_limit DOUBLE,
                PRIMARY KEY (code, trade_date)
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS concept_basic (
                concept_code VARCHAR PRIMARY KEY, concept_name VARCHAR
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS stock_concept_map (
                code VARCHAR, concept_code VARCHAR,
                PRIMARY KEY (code, concept_code)
            )
        """)
