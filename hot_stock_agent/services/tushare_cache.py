"""
Tushare API 本地缓存
用法:
  python tushare_cache.py check <tool_name> [key=val ...]
  python tushare_cache.py save <tool_name> <data_file> [key=val ...]

示例:
  python tushare_cache.py check rt_idx_k ts_code=0*.SH
  python tushare_cache.py save limit_list_d /tmp/data.json trade_date=20260527 limit_type=U
"""
import json, os, sys, time, hashlib

CACHE_DIR = os.path.join(os.path.dirname(__file__), "..", ".cache", "tushare_api")
MANIFEST = os.path.join(CACHE_DIR, "manifest.json")

# 已知频限(秒)
RATE_LIMITS = {
    "rt_idx_k": 90,      # 1次/分钟 + buffer
    "rt_k": 90,
    "limit_list_d": 3660, # 1次/小时 + buffer
    "rt_min": 90,
    "cls_index": 90,
    "limit_list": 90,
    "moneyflow_dc": 90,
}

def _key(tool, params):
    raw = tool + ":" + json.dumps(params, sort_keys=True)
    return hashlib.md5(raw.encode()).hexdigest()


def check(tool, params):
    """检查缓存是否命中且未过期。返回 (hit: bool, data_or_err: str)"""
    os.makedirs(CACHE_DIR, exist_ok=True)
    manifest = {}
    if os.path.exists(MANIFEST):
        with open(MANIFEST) as f:
            manifest = json.load(f)

    k = _key(tool, params)
    ttl = RATE_LIMITS.get(tool, 0)
    if ttl == 0:
        return False, f"no rate-limit known for [{tool}], skip cache"

    if k not in manifest:
        return False, "no cache"

    entry = manifest[k]
    age = time.time() - entry["ts"]
    if age >= ttl:
        return False, f"cache expired ({age:.0f}s ago, ttl={ttl}s)"

    cf = os.path.join(CACHE_DIR, entry["file"])
    if not os.path.exists(cf):
        return False, "cache file missing"

    with open(cf) as f:
        data = json.load(f)
    return True, data


def save(tool, params, data):
    """保存 API 结果到缓存"""
    os.makedirs(CACHE_DIR, exist_ok=True)
    manifest = {}
    if os.path.exists(MANIFEST):
        with open(MANIFEST) as f:
            manifest = json.load(f)

    k = _key(tool, params)
    cf = f"data_{k}.json"
    with open(os.path.join(CACHE_DIR, cf), "w") as f:
        json.dump(data, f, ensure_ascii=False)

    manifest[k] = {"ts": time.time(), "file": cf, "tool": tool, "params": params}
    with open(MANIFEST, "w") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=2)
    return True


def manifest_list():
    """列出所有缓存的条目"""
    if not os.path.exists(MANIFEST):
        print("(empty)")
        return
    with open(MANIFEST) as f:
        m = json.load(f)
    now = time.time()
    for _, v in sorted(m.items(), key=lambda x: x[1]["ts"], reverse=True):
        age = now - v["ts"]
        tool = v["tool"]
        ttl = RATE_LIMITS.get(tool, 0)
        expired = age >= ttl if ttl > 0 else False
        tag = " [EXPIRED]" if expired else " [fresh]"
        ps = ", ".join(f"{kk}={vv}" for kk, vv in v.get("params", {}).items())
        print(f"  {tool}({ps})  {age:.0f}s ago / ttl={ttl}s{tag}")


def manifest_clean():
    """清除所有过期缓存"""
    if not os.path.exists(MANIFEST):
        return 0
    with open(MANIFEST) as f:
        m = json.load(f)
    now = time.time()
    keep = {}
    removed = 0
    for k, v in m.items():
        tool = v["tool"]
        ttl = RATE_LIMITS.get(tool, 0)
        age = now - v["ts"]
        if ttl > 0 and age >= ttl:
            cf = os.path.join(CACHE_DIR, v["file"])
            if os.path.exists(cf):
                os.remove(cf)
            removed += 1
        else:
            keep[k] = v
    with open(MANIFEST, "w") as f:
        json.dump(keep, f, ensure_ascii=False, indent=2)
    return removed


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)

    cmd = sys.argv[1]

    if cmd == "list":
        manifest_list()
        sys.exit(0)

    if cmd == "clean":
        n = manifest_clean()
        print(f"removed {n} expired entries")
        sys.exit(0)

    if len(sys.argv) < 3:
        print("missing args")
        sys.exit(1)

    tool = sys.argv[2]
    params = {}
    for a in sys.argv[3:]:
        if "=" in a:
            k, v = a.split("=", 1)
            params[k] = v

    if cmd == "check":
        hit, result = check(tool, params)
        if hit:
            print("HIT")
            print(json.dumps(result, ensure_ascii=False))
        else:
            print(f"MISS  ({result})")
        sys.exit(0)

    if cmd == "save":
        data_file = tool
        tool = sys.argv[2]
        data_file = sys.argv[3]
        params = {}
        for a in sys.argv[4:]:
            if "=" in a:
                k, v = a.split("=", 1)
                params[k] = v
        with open(data_file) as f:
            data = json.load(f)
        save(tool, params, data)
        print("saved")
        sys.exit(0)

    print(f"unknown command: {cmd}")
    sys.exit(1)
