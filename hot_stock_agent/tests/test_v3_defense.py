from hot_stock_agent.models.state import MarketContext
from hot_stock_agent.reports.generator import generate_outputs


def _pred(rank):
    return {
        "rank": rank,
        "ts_code": f"00000{rank}.SZ",
        "name": f"股票{rank}",
        "total_score": 80 - rank,
        "dimensions": {
            "popularity": 50,
            "capital_flow": 50,
            "technical": 50,
            "concept": 50,
            "institutional": 50,
        },
        "risk_level": "低",
        "risk_flags": [],
        "reason_short": "多维度综合领先",
        "raw": {},
    }


def test_defense_mode_markdown_outputs_top5(tmp_path):
    generate_outputs(
        predictions=[_pred(i) for i in range(1, 11)],
        market_context=MarketContext(trade_date="20260514"),
        reference_date="20260514",
        mode="pre_market",
        cycle="冰点",
        defense_mode=True,
        weights_used={},
        output_dir=tmp_path,
    )

    md = (tmp_path / "prediction.md").read_text(encoding="utf-8")
    assert "| 5 |" in md
    assert "| 6 |" not in md
    assert "防守模式" in md
