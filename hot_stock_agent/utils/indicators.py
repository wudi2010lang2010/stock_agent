"""Technical indicators calculated from OHLCV data (baostock source)"""
import numpy as np
import pandas as pd


def calc_all_indicators(df: pd.DataFrame) -> dict:
    """Calculate all technical indicators from OHLCV DataFrame.
    Input df must have: close, high, low, volume (as float columns).
    Returns dict with indicator values for the LAST row."""
    close = df['close'].astype(float).values
    high = df['high'].astype(float).values
    low = df['low'].astype(float).values
    volume = df['volume'].astype(float).values

    result = {}

    # MACD (12, 26, 9)
    ema12 = _ema(close, 12)
    ema26 = _ema(close, 26)
    dif = ema12 - ema26
    dea = _ema(dif, 9)
    macd_bar = 2 * (dif - dea)
    result['macd_dif'] = float(dif[-1])
    result['macd_dea'] = float(dea[-1])
    result['macd'] = float(macd_bar[-1])

    # KDJ (9, 3, 3)
    k, d, j = _kdj(high, low, close, n=9)
    result['kdj_k'] = float(k[-1])
    result['kdj_d'] = float(d[-1])
    result['kdj_j'] = float(j[-1])

    # RSI (6, 12, 24)
    result['rsi_6'] = _rsi(close, 6)
    result['rsi_12'] = _rsi(close, 12)
    result['rsi_24'] = _rsi(close, 24)

    # MAs
    for period in [5, 10, 20, 60, 250]:
        result[f'ma_{period}'] = float(np.mean(close[-period:])) if len(close) >= period else float(close[-1])

    # BOLL (20, 2)
    if len(close) >= 20:
        ma20 = np.mean(close[-20:])
        std20 = np.std(close[-20:])
        result['boll_upper'] = float(ma20 + 2 * std20)
        result['boll_mid'] = float(ma20)
        result['boll_lower'] = float(ma20 - 2 * std20)
    else:
        result['boll_upper'] = result['boll_mid'] = result['boll_lower'] = float(close[-1])

    # Volume Ratio: today_vol / avg(vol, 5)
    avg_vol5 = np.mean(volume[-6:-1]) if len(volume) >= 6 else volume[-1]
    result['volume_ratio'] = float(volume[-1] / avg_vol5) if avg_vol5 > 0 else 1.0

    # Price data
    result['close'] = float(close[-1])
    result['open'] = float(df['open'].astype(float).values[-1])
    result['high'] = float(high[-1])
    result['low'] = float(low[-1])

    return result


def _ema(data, period):
    """Exponential Moving Average"""
    if len(data) == 0:
        return np.array([0])
    alpha = 2 / (period + 1)
    result = np.zeros_like(data)
    result[0] = data[0]
    for i in range(1, len(data)):
        result[i] = alpha * data[i] + (1 - alpha) * result[i-1]
    return result


def _rsi(close, period):
    """Relative Strength Index (single value)"""
    if len(close) < period + 1:
        return 50.0
    gains = []
    losses = []
    for i in range(1, len(close)):
        diff = close[i] - close[i-1]
        gains.append(diff if diff > 0 else 0)
        losses.append(abs(diff) if diff < 0 else 0)
    avg_gain = np.mean(gains[-period:])
    avg_loss = np.mean(losses[-period:])
    if avg_loss == 0:
        return 100.0
    rs = avg_gain / avg_loss
    return float(100 - 100 / (1 + rs))


def _kdj(high, low, close, n=9):
    """KDJ indicator"""
    length = len(close)
    k = np.zeros(length)
    d = np.zeros(length)
    j = np.zeros(length)

    for i in range(length):
        if i < n - 1:
            k[i] = 50
            d[i] = 50
            j[i] = 50
            continue
        hh = np.max(high[i-n+1:i+1])
        ll = np.min(low[i-n+1:i+1])
        rsv = (close[i] - ll) / (hh - ll) * 100 if hh != ll else 50
        k[i] = 2/3 * k[i-1] + 1/3 * rsv
        d[i] = 2/3 * d[i-1] + 1/3 * k[i]
        j[i] = 3 * k[i] - 2 * d[i]

    return k, d, j
