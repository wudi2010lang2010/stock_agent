"""数据格式化与 JSON I/O 工具"""
import json
import numpy as np
from pathlib import Path
from typing import Optional


class NpEncoder(json.JSONEncoder):
    """处理 numpy 类型的 JSON 编码器"""
    def default(self, obj):
        if isinstance(obj, (np.integer,)):
            return int(obj)
        if isinstance(obj, (np.floating,)):
            return float(obj)
        if isinstance(obj, (np.ndarray,)):
            return obj.tolist()
        if isinstance(obj, (np.bool_,)):
            return bool(obj)
        return super().default(obj)


def load_json(filepath: Path) -> Optional[dict]:
    """安全加载 JSON 文件，不存在或损坏返回 None"""
    if not filepath.exists():
        return None
    try:
        with open(filepath, "r", encoding="utf-8") as f:
            return json.load(f)
    except (json.JSONDecodeError, IOError):
        return None


def save_json(filepath: Path, data: dict | list):
    """写入 JSON 文件，自动创建父目录，处理 numpy 类型"""
    filepath.parent.mkdir(parents=True, exist_ok=True)
    with open(filepath, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2, cls=NpEncoder)


def format_amount(amount: float) -> str:
    """格式化金额：自动选择 亿/万 单位"""
    if abs(amount) >= 1e8:
        return f"{amount / 1e8:.1f}亿"
    if abs(amount) >= 1e4:
        return f"{amount / 1e4:.0f}万"
    return f"{amount:.0f}"


def format_pct(value: float) -> str:
    """格式化百分比"""
    return f"{value:+.1f}%"
