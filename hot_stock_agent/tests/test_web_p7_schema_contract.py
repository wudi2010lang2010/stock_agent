import sqlite3

from hot_stock_agent.storage.db_initializer import DBInitializer


def test_postmarket_reviews_table_created(tmp_path):
    sqlite_path = tmp_path / "web_system.db"
    duckdb_path = tmp_path / "quotes.duckdb"

    DBInitializer(sqlite_path=str(sqlite_path), duckdb_path=str(duckdb_path)).initialize()

    with sqlite3.connect(sqlite_path) as conn:
        conn.row_factory = sqlite3.Row
        columns = {
            row["name"]
            for row in conn.execute("PRAGMA table_info(postmarket_reviews)").fetchall()
        }
        indexes = {
            row["name"]
            for row in conn.execute("PRAGMA index_list(postmarket_reviews)").fetchall()
        }

    assert {
        "review_id",
        "trade_date",
        "status",
        "data_status",
        "source_dashboard_json",
        "summary_json",
        "discipline_json",
        "next_day_focus_json",
        "review_markdown",
        "generated_at",
        "created_at",
        "updated_at",
    }.issubset(columns)
    assert "idx_postmarket_reviews_date" in indexes
