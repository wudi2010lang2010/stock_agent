import os
import sqlite3
from datetime import datetime
from contextlib import contextmanager

class SQLiteStore:
    def __init__(self, db_path: str = None):
        if db_path is None:
            # 默认路径在 hot_stock_agent/data/web_system.db
            base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
            data_dir = os.path.join(base_dir, "data")
            os.makedirs(data_dir, exist_ok=True)
            self.db_path = os.path.join(data_dir, "web_system.db")
        else:
            self.db_path = db_path
            os.makedirs(os.path.dirname(os.path.abspath(self.db_path)), exist_ok=True)
            
        self.init_db()

    @contextmanager
    def get_conn(self):
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        except Exception as e:
            conn.rollback()
            raise e
        finally:
            conn.close()

    def init_db(self):
        from .db_initializer import DBInitializer
        # 这里仅调用 sqlite 相关的初始化
        initializer = DBInitializer(sqlite_path=self.db_path)
        initializer._init_sqlite()
