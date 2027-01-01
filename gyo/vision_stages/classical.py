"""传统 CV 节点：全局或局部阈值提取外轮廓。"""
from __future__ import annotations

from math import isfinite

import cv2

from vision_core.stage import register, Stage
from vision_core.types import Detection, VisionItem


def _number(value) -> bool:
    return type(value) in (float, int) and isfinite(value)


def _threshold(gray, method, polarity, window, contrast):
    if method == "otsu" or polarity == "auto":
        mode = cv2.THRESH_BINARY_INV if polarity == "dark" else cv2.THRESH_BINARY
        binary = cv2.threshold(gray, 0, 255, mode | cv2.THRESH_OTSU)[1]
        if polarity == "auto":
            edges = (binary[0], binary[-1], binary[1:-1, 0], binary[1:-1, -1])
            dark = sum(edge.sum() for edge in edges) > 127.5 * sum(edge.size for edge in edges)
            polarity = "dark" if dark else "light"
            if dark and method == "otsu":
                cv2.bitwise_not(binary, dst=binary)
        if method == "otsu":
            return binary

    # 统一为亮前景。负 C 要求像素比局部加权均值至少亮 contrast 个灰度级。
    foreground = cv2.bitwise_not(gray) if polarity == "dark" else gray
    return cv2.adaptiveThreshold(foreground, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
                                 cv2.THRESH_BINARY, window, -contrast)


@register("contour_propose", check_factory=True)
def contour_propose(min_area: float = 500.0, polarity: str = "dark", *,
                    method: str = "otsu", window: int = 51, contrast: int = 7,
                    morphology: int = 0, max_area_ratio: float = 1.0,
                    min_fill: float = 0.0) -> Stage:
    """auto 根据边缘估计明暗。adaptive 适合光照不均、前景明暗已知的场景。"""
    if polarity not in ("auto", "dark", "light"):
        raise ValueError("contour_propose: polarity 必须为 auto、dark 或 light")
    if method not in ("otsu", "adaptive"):
        raise ValueError("contour_propose: method 必须为 otsu 或 adaptive")
    if not _number(min_area) or min_area < 0:
        raise ValueError("contour_propose: min_area 必须为非负有限数")
    if type(window) is not int or not (3 <= window <= 255 and window % 2):
        raise ValueError("contour_propose: window 必须为 3 到 255 之间的奇数")
    if type(contrast) is not int or not 1 <= contrast <= 255:
        raise ValueError("contour_propose: contrast 必须为 1 到 255 之间的整数")
    if type(morphology) is not int or (morphology and not (3 <= morphology <= 31 and morphology % 2)):
        raise ValueError("contour_propose: morphology 必须为 0 或 3 到 31 之间的奇数")
    if not _number(max_area_ratio) or not 0 < max_area_ratio <= 1:
        raise ValueError("contour_propose: max_area_ratio 必须在 (0, 1] 内")
    if not _number(min_fill) or not 0 <= min_fill <= 1:
        raise ValueError("contour_propose: min_fill 必须在 [0, 1] 内")
    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (morphology, morphology)) if morphology else None

    def _run(item: VisionItem) -> VisionItem:
        if item.image is None:
            raise ValueError("contour_propose: 无图像")
        img = item.image
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY) if img.ndim == 3 else img
        binary = _threshold(gray, method, polarity, window, contrast)
        if kernel is not None:
            binary = cv2.morphologyEx(binary, cv2.MORPH_OPEN, kernel)
            binary = cv2.morphologyEx(binary, cv2.MORPH_CLOSE, kernel)
        contours, _ = cv2.findContours(binary, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        max_area = gray.size * max_area_ratio
        dets = []
        for contour in contours:
            area = cv2.contourArea(contour)
            if not min_area <= area <= max_area:
                continue
            x, y, w, h = cv2.boundingRect(contour)
            if area < min_fill * w * h:
                continue
            dets.append(Detection(box=(float(x), float(y), float(x + w), float(y + h)),
                                  label="object", score=1.0, is_proposal=True))
        return item.with_(detections=item.detections + tuple(dets))
    return _run
