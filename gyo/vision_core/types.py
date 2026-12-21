"""统一数据协议：流水线各节点之间流转的唯一数据结构。"""
from __future__ import annotations

from dataclasses import dataclass, field, replace
from math import ceil, floor, isfinite
from typing import Any

import numpy as np

# (x1, y1, x2, y2) 左闭右开，上闭下开
Box = tuple[float, float, float, float]


@dataclass(frozen=True)
class Detection:
    box: Box
    label: str
    score: float
    is_proposal: bool = False  # 传统候选框保留兼容分值，但不参与模型置信度统计。

    def clipped_box(self, width: int, height: int) -> Box | None:
        """保留浮点精度，排除无效框和与图像无交集的框。"""
        if not all(map(isfinite, self.box)):
            return None
        x1, y1, x2, y2 = self.box
        x1, y1 = max(0, x1), max(0, y1)
        x2, y2 = min(width, x2), min(height, y2)
        if x1 >= x2 or y1 >= y2:
            return None
        return x1, y1, x2, y2

    def pixel_box(self, width: int, height: int) -> tuple[int, int, int, int] | None:
        """向外取整，覆盖所有与目标相交的像素。"""
        box = self.clipped_box(width, height)
        if box is None:
            return None
        x1, y1, x2, y2 = box
        return floor(x1), floor(y1), ceil(x2), ceil(y2)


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

    def visible_detections(self) -> tuple[Detection, ...]:
        """保留与当前图像相交的有效检测框，坐标限制在图像内。"""
        if self.image is None:
            return self.detections
        h, w = self.image.shape[:2]
        visible = []
        for det in self.detections:
            box = det.clipped_box(w, h)
            if box is not None:
                visible.append(det if box == det.box else replace(det, box=box))
        return tuple(visible)
