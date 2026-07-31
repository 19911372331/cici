"""统一数据协议：流水线各节点之间流转的唯一数据结构。"""
from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import Any

import numpy as np

# (x1, y1, x2, y2) 像素坐标
Box = tuple[float, float, float, float]


@dataclass(frozen=True)
class Detection:
    box: Box
    label: str
    score: float


@dataclass(frozen=True)
class VisionItem:
    """不可变流转单元。

    每个 Stage 消费它并返回携带新增产物的新实例，不做原地修改，
    因此流水线天然支持重放、分支与结果追溯。
    """
    image: np.ndarray | None = None
    meta: dict[str, Any] = field(default_factory=dict)       # 来源路径、原始尺寸、缩放系数等
    detections: tuple[Detection, ...] = ()
    artifacts: dict[str, Any] = field(default_factory=dict)  # 各 stage 产出：裁剪图、文本、embedding、可视化路径...

    def with_(self, **changes: Any) -> "VisionItem":
        return replace(self, **changes)

    def require_image(self) -> np.ndarray:
        """返回 image，若为 None 则抛 ValueError。"""
        if self.image is None:
            raise ValueError(f"VisionItem 无图像，当前 stage 需要图像输入")
        return self.image