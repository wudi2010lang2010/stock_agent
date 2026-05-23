"""DuckDB store tests — match new per-db_path design."""
import os, tempfile, threading
import pytest
from hot_stock_agent.storage.duckdb_store import DuckDBStore


@pytest.fixture
def temp_db_path():
    fd, path = tempfile.mkstemp(suffix=".duckdb")
    os.close(fd)
    os.remove(path)  # DuckDB expects to create the file itself
    yield path
    for ext in ("", ".lock", ".wal"):
        p = path + ext
        if os.path.exists(p):
            os.remove(p)


def test_write_mode_creates_tables_and_writes(temp_db_path):
    store = DuckDBStore(temp_db_path)
    with store.get_conn(write_mode=True) as conn:
        conn.execute("INSERT INTO stock_basic (code, name) VALUES ('000001.SZ', '测试')")
    with store.get_conn(write_mode=False) as conn:
        row = conn.execute("SELECT name FROM stock_basic WHERE code='000001.SZ'").fetchone()
        assert row[0] == "测试"


def test_read_mode_fails_if_db_missing():
    store = DuckDBStore("C:/nonexistent/path/test.duckdb")
    with pytest.raises(FileNotFoundError):
        with store.get_conn(write_mode=False):
            pass


def test_concurrent_writes_are_serialized(temp_db_path):
    errors = []

    def worker(wid):
        try:
            store_w = DuckDBStore(temp_db_path)
            with store_w.get_conn(write_mode=True) as conn:
                conn.execute("CREATE TABLE IF NOT EXISTS lock_test (id INTEGER, worker INTEGER)")
                for i in range(50):
                    conn.execute("INSERT INTO lock_test VALUES (?, ?)", (wid * 1000 + i, wid))
        except Exception as e:
            errors.append(str(e))

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(errors) == 0

    store = DuckDBStore(temp_db_path)
    with store.get_conn(write_mode=False) as conn:
        count = conn.execute("SELECT COUNT(*) FROM lock_test").fetchone()[0]
        assert count == 100
