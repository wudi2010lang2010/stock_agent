from pathlib import Path

from hot_stock_agent.reports.generator import (
    resolve_previous_report_dir,
    resolve_report_dir_for_date,
    resolve_report_input_for_date,
)


def _write_report_input(report_dir: Path, name: str = "top20_report_input.json") -> Path:
    report_dir.mkdir(parents=True, exist_ok=True)
    path = report_dir / name
    path.write_text("{}", encoding="utf-8")
    return path


def test_resolve_report_dir_prefers_exact_date_with_input(tmp_path):
    exact = tmp_path / "20260521"
    suffix = tmp_path / "20260521_pre"
    _write_report_input(exact)
    _write_report_input(suffix)

    resolved = resolve_report_dir_for_date("20260521", reports_dir=tmp_path, require_input=True)

    assert resolved == exact


def test_resolve_report_dir_falls_back_to_suffix_with_input(tmp_path):
    suffix = tmp_path / "20260521_pre"
    _write_report_input(suffix)

    resolved = resolve_report_dir_for_date("20260521", reports_dir=tmp_path, require_input=True)

    assert resolved == suffix


def test_resolve_report_dir_skips_empty_exact_when_input_required(tmp_path):
    exact = tmp_path / "20260521"
    suffix = tmp_path / "20260521_v319_verify"
    exact.mkdir()
    _write_report_input(suffix)

    resolved = resolve_report_dir_for_date("20260521", reports_dir=tmp_path, require_input=True)

    assert resolved == suffix


def test_resolve_report_dir_uses_latest_suffix_with_input(tmp_path):
    old_dir = tmp_path / "20260521_pre"
    new_dir = tmp_path / "20260521_v319_verify"
    _write_report_input(old_dir)
    _write_report_input(new_dir)
    old_time = 1_700_000_000
    new_time = 1_700_000_100
    for path in (old_dir, old_dir / "top20_report_input.json"):
        path.touch()
        import os
        os.utime(path, (old_time, old_time))
    for path in (new_dir, new_dir / "top20_report_input.json"):
        path.touch()
        import os
        os.utime(path, (new_time, new_time))

    resolved = resolve_report_dir_for_date("20260521", reports_dir=tmp_path, require_input=True)

    assert resolved == new_dir


def test_resolve_report_input_for_date_returns_suffix_input(tmp_path):
    suffix = tmp_path / "20260521_pre"
    expected = _write_report_input(suffix)

    resolved = resolve_report_input_for_date("20260521", reports_dir=tmp_path)

    assert resolved == expected


def test_resolve_previous_report_dir_uses_previous_trade_date_suffix(tmp_path):
    # 2026-05-18 is Monday, previous trading day is Friday 2026-05-15.
    friday_suffix = tmp_path / "20260515_pre"
    _write_report_input(friday_suffix)

    resolved = resolve_previous_report_dir("20260518", reports_dir=tmp_path, require_input=True)

    assert resolved == friday_suffix
