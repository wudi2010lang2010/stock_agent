"""数据模型定义"""
from pydantic import BaseModel, Field, model_validator
from typing import Optional, List


class MarketContext(BaseModel):
    trade_date: str
    data_basis_date: str = ""
    data_basis_label: str = ""
    breadth_available: bool = False
    daily_info_available: bool = False
    limit_stats_available: bool = False
    sector_available: bool = False
    market_context_quality: str = "low"
    market_context_warnings: List[str] = Field(default_factory=list)
    market_permission: str = "数据不足"
    market_permission_reason: str = ""
    up_count: int = 0
    down_count: int = 0
    up_down_ratio: float = 0.0
    total_amount: float = 0.0
    sentiment: str = "中性"
    limit_up_count: Optional[int] = 0
    limit_down_count: Optional[int] = 0
    advance_rate: float = 0.0
    blow_up_rate: float = 0.0
    max_ladder: Optional[int] = 0
    ladder_healthy: bool = True
    high_position_feedback: str = ""
    money_loss_effect: str = ""
    theme_persistence: str = ""
    top_sector_name: str = ""
    top_sector_pct: float = 0.0
    market_volatility_warning: bool = False
    market_volatility_detail: str = ""
    north_flow_total: float = 0.0
    north_flow_detail: str = ""

    @model_validator(mode="after")
    def _default_data_basis_date(self):
        if not self.data_basis_date:
            self.data_basis_date = self.trade_date
        return self


class DimensionScores(BaseModel):
    popularity: float = 0.0
    capital_flow: float = 0.0
    technical: float = 0.0
    concept: float = 0.0
    institutional: float = 0.0


class ScoredStock(BaseModel):
    rank: int = 0
    ts_code: str
    name: str = ""
    total_score: float = 0.0
    dimensions: DimensionScores = Field(default_factory=DimensionScores)
    risk_level: str = "低"
    risk_flags: List[str] = Field(default_factory=list)
    reason_short: str = ""
    reason_full: str = ""
    positive_catalyst: str = ""
    negative_risk: str = ""
    contrarian_view: str = ""
    conflict_alerts: List[str] = Field(default_factory=list)
    game_state: str = ""
    is_alpha: bool = False
    alpha_type: str = ""
    alpha_thesis: str = ""
    intraday_strength: float = 0.0
    sector_role: str = ""
    sector_name: str = ""
    tag: str = ""
    dimension_scores_raw: dict = Field(default_factory=dict)


class PredictionReport(BaseModel):
    generated_at: str = ""
    mode: str = "pre_market"
    reference_date: str = ""
    market_context: MarketContext = Field(default_factory=MarketContext)
    predictions: List[ScoredStock] = Field(default_factory=list)
    watch_list: List[ScoredStock] = Field(default_factory=list)
    cycle: str = "混沌"
    defense_mode: bool = False
    weights_used: dict = Field(default_factory=dict)


class LedgerEntry(BaseModel):
    date: str
    predictions: List[dict] = Field(default_factory=list)


class ReviewEntry(BaseModel):
    date: str
    confirmed: List[dict] = Field(default_factory=list)
    falsified: List[dict] = Field(default_factory=list)
    uncertain: List[dict] = Field(default_factory=list)
    win_rate: float = 0.0


class BlacklistEntry(BaseModel):
    ts_code: str
    name: str
    fail_reason: str
    added_date: str
    ttl_days: int = 30
    released: bool = False
    released_reason: str = ""
    released_date: str = ""


class CycleState(BaseModel):
    date: str
    cycle: str
    defense_mode: bool = False
    limit_up_count_3d: List[int] = Field(default_factory=list)
    blow_rate_3d: List[float] = Field(default_factory=list)
    win_rate_3d: List[float] = Field(default_factory=list)
    max_ladder_3d: List[int] = Field(default_factory=list)
