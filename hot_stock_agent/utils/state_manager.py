"""学习闭环状态管理：ledger, blacklist, cycle, reviews"""
import json
from pathlib import Path
from datetime import datetime, timedelta
from typing import Optional, List
from ..config import settings
from .formatters import load_json, save_json


# ── Ledger ──────────────────────────────────────────

def append_ledger(date: str, predictions: list):
    ledger = load_json(settings.LEDGER_FILE) or {"entries": []}
    ledger["entries"].append({
        "date": date,
        "predictions": predictions,
        "recorded_at": datetime.now().isoformat(),
    })
    save_json(settings.LEDGER_FILE, ledger)


def get_recent_predictions(days: int = 5) -> list:
    ledger = load_json(settings.LEDGER_FILE)
    if not ledger:
        return []
    return ledger.get("entries", [])[-days:]


# ── Reviews ─────────────────────────────────────────

def save_review(date: str, confirmed: list, falsified: list, uncertain: list, win_rate: float, metrics: dict = None):
    review = {
        "date": date,
        "confirmed": confirmed,
        "falsified": falsified,
        "uncertain": uncertain,
        "win_rate": round(win_rate, 3),
        "metrics": metrics or {},
    }
    save_json(settings.REVIEWS_DIR / f"{date}.json", review)


def load_review(date: str) -> Optional[dict]:
    return load_json(settings.REVIEWS_DIR / f"{date}.json")


# ── Blacklist ───────────────────────────────────────

def add_blacklist(ts_code: str, name: str, fail_reason: str):
    bl = load_json(settings.BLACKLIST_FILE) or {"entries": []}
    existing = [e for e in bl["entries"] if e["ts_code"] == ts_code and not e.get("released")]
    if existing:
        return
    bl["entries"].append({
        "ts_code": ts_code,
        "name": name,
        "fail_reason": fail_reason,
        "added_date": datetime.now().strftime("%Y%m%d"),
        "released": False,
        "released_reason": "",
        "released_date": "",
    })
    save_json(settings.BLACKLIST_FILE, bl)


def check_blacklist_release():
    bl = load_json(settings.BLACKLIST_FILE)
    if not bl:
        return
    changed = False
    today = datetime.now()
    for entry in bl.get("entries", []):
        if entry.get("released"):
            continue
        added_dt = datetime.strptime(entry["added_date"], "%Y%m%d")
        if (today - added_dt).days > settings.CANDIDATE_BLACKLIST_TTL_DAYS:
            entry["released"] = True
            entry["released_reason"] = "TTL 过期"
            entry["released_date"] = today.strftime("%Y%m%d")
            changed = True
    if changed:
        save_json(settings.BLACKLIST_FILE, bl)


# ── Cycle ───────────────────────────────────────────

def update_cycle(limit_up_count: int, blow_rate: float, win_rate: float, max_ladder: int):
    current = load_json(settings.CYCLE_FILE) or {
        "cycle": "混沌", "defense_mode": False,
        "limit_up_count_3d": [], "blow_rate_3d": [],
        "win_rate_3d": [], "max_ladder_3d": [],
    }

    window = settings.CYCLE_THRESHOLDS["cycle_window"]

    current.setdefault("limit_up_count_3d", []).append(limit_up_count)
    current.setdefault("blow_rate_3d", []).append(blow_rate)
    current.setdefault("win_rate_3d", []).append(win_rate)
    current.setdefault("max_ladder_3d", []).append(max_ladder)

    for key in ["limit_up_count_3d", "blow_rate_3d", "win_rate_3d", "max_ladder_3d"]:
        if len(current[key]) > window:
            current[key] = current[key][-window:]

    avg_lu = sum(current.get("limit_up_count_3d", [0])) / max(len(current.get("limit_up_count_3d", [1])), 1)
    avg_blow = sum(current.get("blow_rate_3d", [0])) / max(len(current.get("blow_rate_3d", [1])), 1)
    avg_win = sum(current.get("win_rate_3d", [0])) / max(len(current.get("win_rate_3d", [1])), 1)
    avg_ladder = max(current.get("max_ladder_3d", [0]))

    if avg_lu > settings.CYCLE_THRESHOLDS["limit_up_bull"] and avg_ladder >= settings.CYCLE_THRESHOLDS["ladder_min_healthy"]:
        new_cycle = "主升"
    elif avg_blow > settings.CYCLE_THRESHOLDS["blow_rate_cooling"]:
        new_cycle = "退潮"
    elif avg_lu < settings.CYCLE_THRESHOLDS["limit_up_frozen"]:
        new_cycle = "冰点"
    else:
        new_cycle = "混沌"

    if new_cycle != current.get("cycle"):
        current["_candidate_cycle"] = new_cycle
        current["_candidate_days"] = current.get("_candidate_days", 0) + 1
        if current["_candidate_days"] >= settings.CYCLE_THRESHOLDS["consecutive_days"]:
            current["cycle"] = new_cycle
            current.pop("_candidate_cycle", None)
            current.pop("_candidate_days", None)
    else:
        current.pop("_candidate_cycle", None)
        current.pop("_candidate_days", None)

    if avg_win < settings.DEFENSE_WIN_RATE_THRESHOLD:
        current["defense_mode"] = True
    else:
        current["defense_mode"] = False

    current["date"] = datetime.now().strftime("%Y%m%d")
    save_json(settings.CYCLE_FILE, current)
    return current
