"""全局配置：权重、阈值、模式定义"""
import os
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

PROJECT_ROOT = BASE_DIR

# ── tushare ──────────────────────────────────────────
TUSHARE_TOKEN = os.environ.get("TUSHARE_TOKEN", "")
IWENCAI_API_KEY = os.environ.get("IWENCAI_API_KEY", "")
IWENCAI_KEY = IWENCAI_API_KEY  # backward compat
IWENCAI_BASE_URL = os.environ.get("IWENCAI_BASE_URL", "")
IWENCAI_BASE = IWENCAI_BASE_URL or os.environ.get("IWENCAI_BASE", "") or "https://openapi.iwencai.com"

# ── 限流（秒）────────────────────────────────────────
LONG_WAVE = 0.8           # Phase 1 实测：5/5 成功，0.6-0.8s/次，取最大耗时

# ── 五维权重（静态基准，混沌期使用）────────────────
DEFAULT_WEIGHTS = {
    "popularity":      0.30,
    "capital_flow":    0.25,
    "technical":       0.20,
    "concept":         0.15,
    "institutional":   0.10,
}

# 自适应权重（按周期）
ADAPTIVE_WEIGHTS = {
    "主升": {"popularity": 0.35, "capital_flow": 0.20, "technical": 0.15, "concept": 0.25, "institutional": 0.05},
    "混沌": {"popularity": 0.30, "capital_flow": 0.25, "technical": 0.20, "concept": 0.15, "institutional": 0.10},
    "退潮": {"popularity": 0.20, "capital_flow": 0.35, "technical": 0.10, "concept": 0.15, "institutional": 0.20},
    "冰点": {"popularity": 0.15, "capital_flow": 0.30, "technical": 0.25, "concept": 0.15, "institutional": 0.15},
}

# 自适应权重平滑系数
WEIGHT_SMOOTH = 0.2       # target_weight * 0.2 + yesterday_weight * 0.8

# ── 周期判定阈值 ────────────────────────────────────
CYCLE_THRESHOLDS = {
    "limit_up_bull": 80,
    "limit_up_frozen": 50,
    "blow_rate_cooling": 0.40,
    "ladder_min_healthy": 4,
    "consecutive_days": 2,
    "cycle_window": 3,
}

# ── 候选池过滤阈值 ──────────────────────────────────
CANDIDATE_MIN_AMOUNT = 5000          # 最小成交额 5000万(单位:万元，匹配 circ_mv*turnover/100)
CANDIDATE_MIN_TURNOVER = 0.01
CANDIDATE_BLACKLIST_TTL_DAYS = 30
CANDIDATE_SECTOR_LIMIT = 3
CANDIDATE_HOT_TOP_N = 50
CANDIDATE_ACTIVE_TOP_N_NORMAL = 80
CANDIDATE_ACTIVE_TOP_N_DEGRADED = 120

# ── 防守模式 ────────────────────────────────────────
DEFENSE_WIN_RATE_THRESHOLD = 0.40
DEFENSE_TOP_N = 5

# ── 前 50 精算 ─────────────────────────────────────
ELITE_COUNT = 50           # v2.2: 东财 reportapi 替代 tushare report_rc (无限流), 恢复 50

# ── Top 20 输出 ────────────────────────────────────
OUTPUT_TOP_N = 20
FINAL_TOP_N = 10
CONCEPT_DETAIL_MAX_CALLS = 50
CONCEPT_DETAIL_MAX_MISSES = 5
CONCEPT_DETAIL_TIMEOUT_SECONDS = 3.0
REFINE_POOL_COARSE_TOP_N = 40
REFINE_POOL_MAX_SIZE = 50
INSTITUTIONAL_REPORT_MAX_MISSES = 5
CAPITAL_FLOW_BACKUP_FUND_FLOW_MAX = 2
CAPITAL_FLOW_BACKUP_FUND_FLOW_TIMEOUT = 5.0
MARKET_CONTEXT_TOP_SECTOR_LIMIT = 3
LIMIT_LIST_D_FAILURE_TTL_SECONDS = 70

# ── V3 report input compatibility ─────────────────────
REPORT_INPUT_FILE = "top20_report_input.json"
LEGACY_REPORT_INPUT_FILE = "top20_claude.json"
WRITE_LEGACY_REPORT_INPUT = True

# ── 风险阈值 ───────────────────────────────────────
RISK_LADDER_OVERHEAT = 3
RISK_RSI_OVERBOUGHT = 85
RISK_TURNOVER_ABNORMAL = 0.20
RISK_OPEN_TIMES = 2

# ── 开盘校验阈值 ────────────────────────────────────
OPENING_STRONG_PCT = 0.03
OPENING_STRONG_VR = 2.0
OPENING_WEAK_PCT = -0.015
OPENING_FAKE_PCT = 0.03
OPENING_FAKE_VR = 1.0

# ── 缓存 ───────────────────────────────────────────
CACHE_DIR = BASE_DIR / ".cache"
CACHE_TTL_HOURS = 24

# ── State ───────────────────────────────────────────
STATE_DIR = BASE_DIR / "state"
STATE_DIR.mkdir(parents=True, exist_ok=True)
LEDGER_FILE = STATE_DIR / "trades.json"
BLACKLIST_FILE = STATE_DIR / "blacklist.json"
CYCLE_FILE = STATE_DIR / "cycle.json"
REVIEWS_DIR = STATE_DIR / "reviews"
REVIEWS_DIR.mkdir(parents=True, exist_ok=True)
CIRCUIT_LOG = STATE_DIR / "circuit_log.json"

# ── 报告输出 ────────────────────────────────────────
REPORTS_DIR = BASE_DIR / "output" / "reports"
