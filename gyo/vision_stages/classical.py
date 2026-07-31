"""传统 CV 节点：无深度学习依赖，用于跑通端到端骨架与快速基线。"""
from __future__ import annotations

import cv2

from vision_core.stage import register, Stage
from vision_core.types import Detection, VisionItem


@register("contour_propose")
def contour_propose(min_area: float = 500.0) -> Stage:
    """基于连通域的目标候选框提取。

    原型期充当占位检测器，验证流水线契约；
    接入真实模型后在配置里整节点替换为 yolo_detect 即可，上下游不动。
    """
    def _run(item: VisionItem) -> VisionItem:
        if item.image is None:
            raise ValueError("contour_propose: 无图像")
        img = item.image
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY) if img.ndim == 3 else img
        binary = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)[1]
        contours, _ = cv2.findContours(binary, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        dets = tuple(
            Detection(box=(float(x), float(y), float(x + w), float(y + h)),
                      label="object", score=1.0)
            for c in contours
            if cv2.contourArea(c) >= min_area
            for x, y, w, h in [cv2.boundingRect(c)]
        )
        return item.with_(detections=item.detections + dets)
    return _run