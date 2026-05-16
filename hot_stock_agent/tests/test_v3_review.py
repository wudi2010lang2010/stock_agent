from hot_stock_agent.main import calculate_review_metrics


def test_calculate_review_metrics_top5_top10_and_average():
    predictions = [{"ts_code": f"00000{i}.SZ"} for i in range(1, 11)]
    pct_map = {
        "000001.SZ": 1.0,
        "000002.SZ": -1.0,
        "000003.SZ": 2.0,
        "000004.SZ": -2.0,
        "000005.SZ": 3.0,
        "000006.SZ": 0.5,
        "000007.SZ": -0.5,
        "000008.SZ": 1.5,
        "000009.SZ": -3.5,
        "0000010.SZ": 4.0,
    }

    metrics = calculate_review_metrics(predictions, pct_map, hot_overlap=4)

    assert metrics["top5_positive_rate"] == 0.6
    assert metrics["top10_positive_rate"] == 0.6
    assert metrics["hot_overlap_rate"] == 0.4
    assert metrics["drop_over_3_count"] == 1
