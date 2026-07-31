"""输入输出节点：加载图片、可视化落盘。"""
from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np

from vision_core.stage import register, Stage
from vision_core.types import VisionItem

_VISUALIZATION_KEY = "visualization"


def _imread_unicode(path: str | Path, flags: int = cv2.IMREAD_COLOR) -> np.ndarray | None:
    """兼容 Windows 中文路径的图片读取（np.fromfile + imdecode）。"""
    buf = np.fromfile(str(path), dtype=np.uint8)
    if buf.size == 0:
        return None
    return cv2.imdecode(buf, flags)


def _imwrite_unicode(path: str | Path, img: np.ndarray) -> bool:
    """兼容 Windows 中文路径的图片写入（imencode + tofile）。"""
    ext = Path(path).suffix
    success, buf = cv2.imencode(ext, img)
    if not success:
        return False
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    buf.tofile(str(path))
    return True


@register("load")
def load() -> Stage:
    """从 meta.source 读取图片；image 已存在时直接透传。
    
    使用 np.fromfile + cv2.imdecode 方案，兼容 Windows 中文路径。
    """
    def _run(item: VisionItem) -> VisionItem:
        if item.image is not None:
            return item
        src = item.meta.get("source")
        if src is None:
            raise ValueError("load: meta.source 为空，且未提供 image")
        img = _imread_unicode(str(src))
        if img is None:
            raise FileNotFoundError(f"load: 无法读取图片 {src}")
        h, w = img.shape[:2]
        return item.with_(image=img, meta={**item.meta, "width": w, "height": h})
    return _run


@register("visualize")
def visualize(out: str | Path, draw_labels: bool = True) -> Stage:
    out = Path(out)

    def _run(item: VisionItem) -> VisionItem:
        if item.image is None:
            raise ValueError("visualize: 无图像可绘制")
        h, w = item.image.shape[:2]
        canvas = item.image.copy()
        for det in item.detections:
            x1, y1, x2, y2 = map(int, det.box)
            # 裁剪到图像边界内
            x1, y1 = max(0, x1), max(0, y1)
            x2, y2 = min(w, x2), min(h, y2)
            cv2.rectangle(canvas, (x1, y1), (x2, y2), (0, 200, 0), 2)
            if draw_labels:
                tx, ty = x1, max(0, y1 - 6)
                if ty < h:
                    cv2.putText(canvas, f"{det.label} {det.score:.2f}",
                                (tx, ty), cv2.FONT_HERSHEY_SIMPLEX,
                                0.5, (0, 200, 0), 1)
        if not _imwrite_unicode(out, canvas):
            raise IOError(f"visualize: 无法写入图片 {out}")
        return item.with_(artifacts={**item.artifacts, _VISUALIZATION_KEY: str(out)})
    return _run