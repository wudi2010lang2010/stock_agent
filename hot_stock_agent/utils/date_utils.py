"""交易日历工具、模式判断"""
from datetime import datetime, timedelta
import pandas as pd


def is_trade_day(date_str: str) -> bool:
    """判断是否为交易日（简化版：周一至周五）"""
    dt = datetime.strptime(date_str, "%Y%m%d")
    if dt.weekday() >= 5:
        return False
    return True


def get_prev_trade_date(date_str: str, n: int = 1) -> str:
    """获取前 N 个交易日"""
    dt = datetime.strptime(date_str, "%Y%m%d")
    count = 0
    while count < n:
        dt = dt - timedelta(days=1)
        if dt.weekday() < 5:
            count += 1
    return dt.strftime("%Y%m%d")


def get_trade_date_range(end_date: str, days: int) -> tuple:
    """获取日期范围（start_date, end_date）"""
    start = get_prev_trade_date(end_date, days)
    return start, end_date


def today_str() -> str:
    """返回今天的 YYYYMMDD 格式"""
    return datetime.now().strftime("%Y%m%d")


def month_str(date_str: str = None) -> str:
    """返回 YYYYMM 格式"""
    if date_str is None:
        return datetime.now().strftime("%Y%m")
    return date_str[:6]


def days_between(d1: str, d2: str) -> int:
    """两个日期之间的自然日数"""
    a = datetime.strptime(d1, "%Y%m%d")
    b = datetime.strptime(d2, "%Y%m%d")
    return abs((b - a).days)
