"""预处理节点：缩放、灰度等纯图像变换。"""
from __future__ import annotations

from dataclasses import replace

import cv2

from vision_core.stage import register, Stage
from vision_core.types import VisionItem


@register("resize", check_factory=True)
def resize(max_side: int = 1280) -> Stage:
    """等比缩放至最长边不超过 max_side，缩放系数记入 meta 供坐标还原。"""
    if type(max_side) is not int or max_side <= 0:
        raise ValueError(f"resize: max_side 必须是 > 0 的整数，收到 {max_side}")

    def _run(item: VisionItem) -> VisionItem:
        if item.image is None:
            raise ValueError("resize: 无图像")
        h, w = item.image.shape[:2]
        scale = min(1.0, max_side / max(h, w))
        meta = {**item.meta, "scale": scale}
        meta.setdefault("original_size", (w, h))
        if scale == 1.0:
            return item.with_(meta=meta)
        new_w, new_h = round(w * scale), round(h * scale)
        if new_w < 1 or new_h < 1:
            raise ValueError(f"resize: 缩放后尺寸过小 ({new_w}x{new_h})，检查 max_side")
        resized = cv2.resize(item.image, (new_w, new_h))
        # 多次缩放或在检测之后缩放时，已有框也须匹配当前像素网格。
        sx, sy = new_w / w, new_h / h
        detections = tuple(
            replace(d, box=(d.box[0] * sx, d.box[1] * sy, d.box[2] * sx, d.box[3] * sy))
            for d in item.detections
        )
        return item.with_(image=resized, detections=detections,
                          meta={**meta, "width": new_w, "height": new_h})
    return _run


@register("grayscale")
def grayscale() -> Stage:
    def _run(item: VisionItem) -> VisionItem:
        if item.image is None:
            raise ValueError("grayscale: 无图像")
        if item.image.ndim == 2:
            return item
        return item.with_(image=cv2.cvtColor(item.image, cv2.COLOR_BGR2GRAY))
    return _run
