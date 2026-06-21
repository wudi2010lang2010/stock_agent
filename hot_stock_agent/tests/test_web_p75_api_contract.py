from fastapi.testclient import TestClient

from hot_stock_agent.storage.db_initializer import DBInitializer
from hot_stock_agent.storage.sqlite_store import SQLiteStore
from hot_stock_agent.storage.duckdb_store import DuckDBStore
from hot_stock_agent.services.task_service import TaskService, TaskRunner
from hot_stock_agent.web.backend.app import app


def _client(tmp_path):
    sqlite_path = tmp_path / "web_system.db"
    duckdb_path = tmp_path / "quotes.duckdb"
    DBInitializer(sqlite_path=str(sqlite_path), duckdb_path=str(duckdb_path)).initialize()
    app.state.sqlite_store = SQLiteStore(str(sqlite_path))
    app.state.duck_store = DuckDBStore(str(duckdb_path))
    app.state.task_service = TaskService(app.state.sqlite_store)
    app.state.task_runner = TaskRunner(app.state.task_service)
    return TestClient(app)


def test_trading_data_preview(tmp_path):
    client = _client(tmp_path)
    resp = client.get("/api/v1/maintenance/trading-data-preview")
    assert resp.status_code == 200
    body = resp.json()
    assert "buy_plans" in body
    assert "trades" in body
    assert "positions" in body
    assert "workflow_runs" not in body


def test_clear_test_trading_data_rejects_wrong_text(tmp_path):
    client = _client(tmp_path)
    resp = client.post(
        "/api/v1/maintenance/clear-test-trading-data",
        json={"confirm_text": "错字"},
    )
    assert resp.status_code == 400
    assert "确认文字" in resp.text


def test_clear_test_trading_data_requires_confirm(tmp_path):
    client = _client(tmp_path)
    resp = client.post(
        "/api/v1/maintenance/clear-test-trading-data",
        json={"confirm_text": ""},
    )
    assert resp.status_code == 400
    assert "确认文字" in resp.text


def test_recompute_statistics_returns_started(tmp_path):
    client = _client(tmp_path)
    resp = client.post("/api/v1/maintenance/recompute-statistics")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "started"
    assert body["task_id"] is not None
    assert "已启动" in body["message"]


def test_backups_list(tmp_path):
    client = _client(tmp_path)
    resp = client.get("/api/v1/maintenance/backups")
    assert resp.status_code == 200
    body = resp.json()
    assert "backups" in body
    assert isinstance(body["backups"], list)


# ---- 定时任务 API 测试 ----
def test_get_scheduler_jobs(tmp_path):
    client = _client(tmp_path)
    resp = client.get("/api/v1/scheduler/jobs")
    assert resp.status_code == 200
    body = resp.json()
    assert "enabled" in body
    assert "jobs" in body
    assert body["enabled"] is False
    assert len(body["jobs"]) >= 7


def test_set_scheduler_enabled(tmp_path):
    client = _client(tmp_path)
    resp = client.post(
        "/api/v1/scheduler/enabled",
        json={"enabled": True},
    )
    assert resp.status_code == 200
    assert resp.json()["enabled"] is True

    # 关闭
    resp = client.post(
        "/api/v1/scheduler/enabled",
        json={"enabled": False},
    )
    assert resp.status_code == 200
    assert resp.json()["enabled"] is False


def test_set_scheduler_job_enabled(tmp_path):
    client = _client(tmp_path)
    # 先获取 job 列表
    jobs_resp = client.get("/api/v1/scheduler/jobs")
    job_id = jobs_resp.json()["jobs"][0]["job_id"]

    resp = client.post(
        f"/api/v1/scheduler/jobs/{job_id}/enabled",
        json={"enabled": True},
    )
    assert resp.status_code == 200
    assert resp.json()["enabled"] is True


def test_scheduler_job_run_once(tmp_path):
    client = _client(tmp_path)
    jobs_resp = client.get("/api/v1/scheduler/jobs")
    job_id = jobs_resp.json()["jobs"][0]["job_id"]

    resp = client.post(f"/api/v1/scheduler/jobs/{job_id}/run-once")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "started"
    assert body["task_id"] is not None


def test_scheduler_nonexistent_job_run_once_returns_404(tmp_path):
    client = _client(tmp_path)
    resp = client.post("/api/v1/scheduler/jobs/nonexistent/run-once")
    assert resp.status_code == 404


def test_scheduler_nonexistent_job_enabled_returns_404(tmp_path):
    client = _client(tmp_path)
    resp = client.post(
        "/api/v1/scheduler/jobs/nonexistent/enabled",
        json={"enabled": True},
    )
    assert resp.status_code == 404


def test_scheduler_daemon_switch_is_independent_from_monitor(monkeypatch):
    import hot_stock_agent.web.backend.app as app_module

    monkeypatch.setenv("HSA_DISABLE_MONITOR", "1")
    monkeypatch.delenv("HSA_DISABLE_SCHEDULER", raising=False)
    assert app_module._monitor_daemon_enabled() is False
    assert app_module._scheduler_daemon_enabled() is True

    monkeypatch.delenv("HSA_DISABLE_MONITOR", raising=False)
    monkeypatch.setenv("HSA_DISABLE_SCHEDULER", "1")
    assert app_module._monitor_daemon_enabled() is True
    assert app_module._scheduler_daemon_enabled() is False


# ---- P7.5-D 交易日历 API 测试 ----
def test_calendar_today_endpoint_returns_status(tmp_path):
    client = _client(tmp_path)
    with client.app.state.sqlite_store.get_conn() as conn:
        conn.execute("INSERT INTO trade_calendar VALUES ('SSE', '20260604', 1)")

    res = client.get("/api/v1/calendar/today?date=20260604")

    assert res.status_code == 200
    data = res.json()
    assert data["calendar"]["status"] == "open"
    assert data["calendar"]["auto_run_allowed"] is True


def test_scheduler_jobs_includes_calendar_status(tmp_path):
    client = _client(tmp_path)
    with client.app.state.sqlite_store.get_conn() as conn:
        conn.execute("INSERT INTO trade_calendar VALUES ('SSE', '20260604', 1)")

    res = client.get("/api/v1/scheduler/jobs?date=20260604")

    assert res.status_code == 200
    assert res.json()["calendar"]["status"] == "open"


def test_manual_run_once_closed_day_returns_warning(tmp_path):
    client = _client(tmp_path)
    # 先触发 seed_default_jobs
    client.get("/api/v1/scheduler/jobs")
    with client.app.state.sqlite_store.get_conn() as conn:
        conn.execute("INSERT INTO trade_calendar VALUES ('SSE', '20260606', 0)")

    res = client.post("/api/v1/scheduler/jobs/job_intraday/run-once?date=20260606")

    assert res.status_code == 200
    data = res.json()
    assert data["status"] == "started"
    assert "仅用于调试或复盘" in data["manual_warning"]
