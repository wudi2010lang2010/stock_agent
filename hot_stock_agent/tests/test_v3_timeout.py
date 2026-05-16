import time

import pytest

from hot_stock_agent.utils.baostock_client import _run_with_timeout


def test_run_with_timeout_returns_quickly_when_function_hangs():
    def slow_function():
        time.sleep(2)
        return "done"

    started = time.perf_counter()
    with pytest.raises(Exception):
        _run_with_timeout(slow_function, 0.1)
    elapsed = time.perf_counter() - started

    assert elapsed < 0.5
