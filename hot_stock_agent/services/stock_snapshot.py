"""
股票 & 市场复盘快照 — 增量更新用
分析完存关键数据，下次按间隔天数决定更新力度。

个股 key = ts_code (如 "600584.SH")
市场 key = MARKET_KEY ("_market_review")
"""
import json, os, time

SNAPSHOT_DIR = os.path.join(os.path.dirname(__file__), "..", "data", "stock_snapshots")
INDEX_FILE = os.path.join(SNAPSHOT_DIR, "index.json")
MARKET_KEY = "_market_review"


def _ensure_dir():
    os.makedirs(SNAPSHOT_DIR, exist_ok=True)


def save_snapshot(ts_code, data):
    """保存分析快照"""
    _ensure_dir()
    fpath = os.path.join(SNAPSHOT_DIR, f"{ts_code}.json")
    data["_saved_at"] = time.time()
    data["_ts_code"] = ts_code
    with open(fpath, "w") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    # 更新索引
    idx = {}
    if os.path.exists(INDEX_FILE):
        with open(INDEX_FILE) as f:
            idx = json.load(f)
    idx[ts_code] = {
        "name": data.get("name", ts_code),
        "last_price": data.get("last_price"),
        "last_date": data.get("last_date"),
        "saved_at": time.time(),
        "conclusion": data.get("conclusion", ""),
    }
    with open(INDEX_FILE, "w") as f:
        json.dump(idx, f, ensure_ascii=False, indent=2)


def load_snapshot(ts_code):
    """读取上次分析快照，没有返回None"""
    fpath = os.path.join(SNAPSHOT_DIR, f"{ts_code}.json")
    if not os.path.exists(fpath):
        return None
    with open(fpath) as f:
        return json.load(f)


def list_snapshots():
    """列出所有已存快照"""
    if not os.path.exists(INDEX_FILE):
        return {}
    with open(INDEX_FILE) as f:
        return json.load(f)


def staleness(ts_code):
    """
    评估快照时效性，返回建议操作。

    返回 dict:
      action: "no_snapshot" | "same_day" | "daily_only" | "check_fundamentals" | "full_reanalysis"
      附带 reason / days_old / last_date 供决策用。
    """
    snap = load_snapshot(ts_code)
    if snap is None:
        return {"action": "no_snapshot", "reason": "无历史快照，需全量分析", "days_old": -1, "last_date": None}

    saved_at = snap.get("_saved_at", 0)
    last_date = snap.get("last_date", "unknown")
    days_old = (time.time() - saved_at) / 86400  # 墙上日历天数

    result = {
        "days_old": round(days_old, 1),
        "last_date": last_date,
        "snap": snap,
    }

    # --- 同一天 ---
    if days_old < 1:
        # 同一天：用 rt_k 对比实时价即可，不拉 daily（daily 收盘后才更新）
        result["action"] = "same_day"
        result["reason"] = f"同一天（{last_date}），查实时行情做对比"
        return result

    # --- 1-5 天：只需拉 daily 增量 ---
    if days_old < 5:
        result["action"] = "daily_only"
        result["reason"] = f"间隔 {days_old:.0f} 天，拉 daily(start={last_date}) 增量对比"
        return result

    # --- 5-30 天：拉 daily + daily_basic（PE/PB可能有变） ---
    if days_old < 30:
        result["action"] = "check_fundamentals"
        result["reason"] = f"间隔 {days_old:.0f} 天，拉 daily + daily_basic + 检查支撑阻力是否有效"
        return result

    # --- >30 天：建议全量重新分析 ---
    result["action"] = "full_reanalysis"
    result["reason"] = f"间隔 {days_old:.0f} 天（超过30天），快照已过时，需全量重新分析"
    return result


def market_staleness():
    """
    市场复盘专用时效性评估（比个股更激进）。
    市场热点隔几天可能全换，所以缩短周期。
    """
    s = staleness(MARKET_KEY)
    if s["action"] == "no_snapshot":
        return s
    days = s["days_old"]
    s["snap"] = load_snapshot(MARKET_KEY)

    if days < 1:
        s["action"] = "same_day"
        s["reason"] = "同一天，不需重复复盘"
    elif days < 3:
        # 市场2天内变化通常不大，增量更新即可
        s["action"] = "daily_only"
        s["reason"] = f"间隔 {days:.0f} 天，拉最新 index_daily + cls_index 增量对比"
    else:
        # 超过3天板块热点/市场阶段可能已变，需要更全面的增量
        s["action"] = "check_fundamentals"
        s["reason"] = f"间隔 {days:.0f} 天，热点板块可能轮动，需重新判断市场阶段"
    return s
