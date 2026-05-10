"""端到端 Pipeline 测试（需有效 token 和交易日）"""
import json
from hot_stock_agent.config import settings


def test_candidate_pool():
    """候选池构建：验证非空且过滤 ST/BJ"""
    from hot_stock_agent.agents.supervisor import build_candidate_pool
    trade_date = "20260507"
    candidates = build_candidate_pool(trade_date)
    assert len(candidates) > 0, "候选池为空"
    assert not any(c.endswith(".BJ") for c in candidates), "含北交所股票"
    assert not any("ST" in c for c in candidates), "含ST股票"
    print(f"候选池: {len(candidates)} 只")


def test_output_structure():
    """验证 top20_claude.json 输出结构"""
    trade_date = "20260507"
    claude_path = settings.REPORTS_DIR / trade_date / "top20_claude.json"
    if not claude_path.exists():
        print(f"跳过: {claude_path} 不存在 (需先运行 pipeline)")
        return

    with open(claude_path, "r", encoding="utf-8") as f:
        data = json.load(f)

    assert "predictions" in data
    assert "market_context" in data
    assert len(data["predictions"]) <= 20

    for p in data["predictions"]:
        assert "ts_code" in p
        assert "dimensions" in p
        assert "risk_level" in p
        assert "rsi_6" not in p, "claude json 不应含原始指标值"
        assert "raw" not in p, "claude json 不应含 raw 字段"

    print(f"top20_claude.json 结构正确: {len(data['predictions'])} 条预测")


if __name__ == "__main__":
    test_candidate_pool()
    test_output_structure()
