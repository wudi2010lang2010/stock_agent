import os
import sys
import time
import multiprocessing
import traceback

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from hot_stock_agent.storage.duckdb_store import DuckDBStore, DuckDBLockError

def write_worker(args):
    """尝试获取写锁并写入记录"""
    worker_id, db_path = args
    print(f"Worker {worker_id} starting...")
    try:
        duck_store = DuckDBStore(db_path)
        with duck_store.get_conn(write_mode=True) as conn:
            print(f"Worker {worker_id} acquired write lock.")
            conn.execute("CREATE TABLE IF NOT EXISTS concurrency_test (id INTEGER, worker INTEGER)")
            conn.execute("INSERT INTO concurrency_test VALUES (?, ?)", (worker_id, worker_id))
            time.sleep(0.5)
        print(f"Worker {worker_id} released write lock.")
        return True
    except DuckDBLockError as e:
        print(f"Worker {worker_id} failed to acquire lock: {e}")
        return False
    except Exception as e:
        print(f"Worker {worker_id} unexpected error: {e}")
        traceback.print_exc()
        return False

def test_concurrency():
    print("Testing DuckDB concurrency with portalocker...")
    
    # 提前初始化一次表结构
    try:
        from hot_stock_agent.storage.db_initializer import DBInitializer
        DBInitializer().initialize()
    except Exception as e:
        print("Failed to init duckdb:", e)
    
    # 启动多进程尝试同时获取写锁
    processes = []
    pool = multiprocessing.Pool(processes=3)
    import tempfile
    db_path = os.path.join(tempfile.gettempdir(), "concurrency_test.duckdb")
    results = pool.map(write_worker, [(1, db_path), (2, db_path), (3, db_path)])
    
    pool.close()
    pool.join()
    
    success_count = sum(results)
    print(f"Concurrency Test Results: {success_count} worker(s) successfully acquired the lock.")
    
    # 因为我们在 DuckDBStore 里配置了 timeout=30，所以它们都会等待并最终成功（除非超时）
    # 如果都能成功，说明锁成功把它们串行化了，没有抛出 database is locked（DuckDB 原生错误）
    if success_count == 3:
        print("PASS: All 3 workers acquired the write lock sequentially without DuckDB connection conflicts.")
    else:
        print("FAIL: Lock mechanism failed to serialize writers properly.")
        sys.exit(1)

if __name__ == "__main__":
    test_concurrency()
