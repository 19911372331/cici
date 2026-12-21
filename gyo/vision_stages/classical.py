"""传统 CV 节点：无深度学习依赖，用于跑通端到端骨架与快速基线。"""
from __future__ import annotations

from math import isfinite

import cv2

from vision_core.stage import register, Stage
from vision_core.types import Detection, VisionItem


@register("contour_propose", check_factory=True)
def contour_propose(min_area: float = 500.0, polarity: str = "dark") -> Stage:
    """按前景明暗提取外轮廓。auto 假设图像边界大部分为背景。

    dark 与旧配置兼容，light 用于暗底亮物。
    """
    if polarity not in ("auto", "dark", "light"):
        raise ValueError("contour_propose: polarity 必须为 auto、dark 或 light")
    if not isfinite(min_area) or min_area < 0:
        raise ValueError("contour_propose: min_area 必须为非负有限数")

    def _run(item: VisionItem) -> VisionItem:
        if item.image is None:
            raise ValueError("contour_propose: 无图像")
        img = item.image
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY) if img.ndim == 3 else img
        mode = cv2.THRESH_BINARY_INV if polarity == "dark" else cv2.THRESH_BINARY
        binary = cv2.threshold(gray, 0, 255, mode | cv2.THRESH_OTSU)[1]
        if polarity == "auto":
            # 只检查边界，避免对整幅图再做一次统计。
            edges = (binary[0], binary[-1], binary[1:-1, 0], binary[1:-1, -1])
            if sum(edge.sum() for edge in edges) > 127.5 * sum(edge.size for edge in edges):
                cv2.bitwise_not(binary, dst=binary)
        contours, _ = cv2.findContours(binary, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        dets = tuple(
            Detection(box=(float(x), float(y), float(x + w), float(y + h)),
                      label="object", score=1.0, is_proposal=True)
            for c in contours
            if cv2.contourArea(c) >= min_area
            for x, y, w, h in [cv2.boundingRect(c)]
        )
        return item.with_(detections=item.detections + dets)
    return _run
