import os
import threading
import duckdb
import portalocker

class DuckDBLockError(Exception):
    """DuckDB 旁路锁占用异常"""
    pass

class DuckDBStore:
    _instance = None
    _lock = threading.Lock()

    def __new__(cls, *args, **kwargs):
        with cls._lock:
            if cls._instance is None:
                cls._instance = super(DuckDBStore, cls).__new__(cls)
                cls._instance._initialized = False
            return cls._instance

    def __init__(self, db_path: str = None, write_mode: bool = False):
        with self._lock:
            if getattr(self, "_initialized", False):
                # 如果已经初始化过，且这次是 write_mode，需要确保锁仍然有效
                if write_mode and not getattr(self, 'lock_file', None):
                    self._acquire_write_lock()
                    # 需要重新打开连接为可写
                    if self.conn:
                        self.conn.close()
                    self.conn = duckdb.connect(self.db_path, read_only=False)
                return

            base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
            data_dir = os.path.join(base_dir, "data")
            os.makedirs(data_dir, exist_ok=True)

            if db_path is None:
                self.db_path = os.path.join(data_dir, "quotes.duckdb")
            else:
                self.db_path = db_path
                os.makedirs(os.path.dirname(os.path.abspath(self.db_path)), exist_ok=True)

            self.lock_path = self.db_path + ".lock"
            self.lock_file = None
            self.conn = None

            if write_mode:
                self._acquire_write_lock()

            # 初始化连接
            import os as _os
            if not write_mode and not _os.path.exists(self.db_path):
                # 读模式但库不存在：先创建空库
                _conn = duckdb.connect(self.db_path)
                _conn.close()
            try:
                self.conn = duckdb.connect(self.db_path, read_only=not write_mode)
            except Exception as e:
                if write_mode:
                    self._release_write_lock()
                raise e

            self.init_tables()
            self._initialized = True

    import contextlib

    @property
    def has_write_lock(self) -> bool:
        return getattr(self, 'lock_file', None) is not None

    @contextlib.contextmanager
    def get_conn(self, write_mode: bool = False):
        with self._lock:
            reconnect_needed = False
            if write_mode and not getattr(self, 'lock_file', None):
                self._acquire_write_lock()
                reconnect_needed = True
                
            if reconnect_needed:
                if self.conn:
                    self.conn.close()
                self.conn = duckdb.connect(self.db_path, read_only=False)
                
            yield self.conn

    def _acquire_write_lock(self):
        try:
            self.lock_file = portalocker.Lock(self.lock_path, timeout=30)
            self.lock_file.acquire()
        except portalocker.exceptions.LockException as e:
            raise DuckDBLockError(f"DuckDB 行情库写锁被占用，无法获取写锁: {str(e)}")
            
    def _release_write_lock(self):
        if getattr(self, 'lock_file', None):
            try:
                self.lock_file.release()
            except Exception:
                pass
            self.lock_file = None

    def close(self):
        with self._lock:
            if self.conn:
                try:
                    self.conn.close()
                except Exception:
                    pass
                self.conn = None
            self._release_write_lock()
            self._initialized = False
            DuckDBStore._instance = None

    def init_tables(self):
        # 只有在可写连接下才初始化表结构
        if not getattr(self, 'lock_file', None):
            return

        from .db_initializer import DBInitializer
        initializer = DBInitializer(duckdb_path=self.db_path)
        # initializer 内部会加锁，但这里我们在同一进程，不过 portalocker.Lock 默认是排他的（包括当前进程）
        # 如果内部再加锁可能会阻塞。我们要看一下 db_initializer
        # 为了避免死锁，直接让 DBInitializer 使用无锁的方式或在这里临时释放锁？
        # 其实 db_initializer._init_duckdb() 会自己创建一个连接并尝试加锁，会发生死锁。
        # 更好的做法是在 db_initializer 里创建连接时直接执行，我们这里已经有锁了，可以直接执行建表 SQL，
        # 或者修改 db_initializer 让它可以接受现成的 conn。
        # 这里为了安全起见，先关闭现有的 conn 并释放锁，让 db_initializer 去做，然后再重新打开并加锁。
        self.conn.close()
        self._release_write_lock()
        
        initializer._init_duckdb()
        
        # 重新获取锁并建立连接
        self._acquire_write_lock()
        self.conn = duckdb.connect(self.db_path, read_only=False)
