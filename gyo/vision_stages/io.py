"""输入输出节点：加载图片、可视化落盘。"""
from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np

from vision_core.stage import register, Stage
from vision_core.types import VisionItem
from vision_data.annotate import export_yolo_labels, validate_class_ids
from .render import draw_detections

_VISUALIZATION_KEY = "visualization"


def _imread_unicode(path: str | Path, flags: int = cv2.IMREAD_COLOR) -> np.ndarray | None:
    """兼容 Windows 中文路径的图片读取（np.fromfile + imdecode）。"""
    buf = np.fromfile(str(path), dtype=np.uint8)
    if buf.size == 0:
        return None
    return cv2.imdecode(buf, flags)


def artifact_path(item: VisionItem, default: Path, kind: str) -> Path:
    """HTTP 按请求隔离，批处理按输入图片隔离，单图沿用配置路径。"""
    if "request_id" in item.meta:
        return default.parent / "requests" / item.meta["request_id"] / default.name
    prefix = item.meta.get("batch_prefix")
    if prefix is None:
        return default
    if kind == "labels":
        return Path(prefix).parent / "labels" / Path(prefix).suffix[1:].lower()
    suffix = "" if kind == "crops" else default.suffix
    return Path(f"{prefix}_{kind}{suffix}")


@register("yolo_labels", check_factory=True)
def yolo_labels(out_dir: str | Path = "outputs/labels",
                class_ids: dict[str, int] | None = None, overwrite: bool = False) -> Stage:
    """按图片原名导出 YOLO 预标注，默认保护已修改的标签。"""
    if not isinstance(overwrite, bool):
        raise TypeError("yolo_labels: overwrite 必须是布尔值")
    validate_class_ids(class_ids)
    directory = Path(out_dir)

    def _run(item: VisionItem) -> VisionItem:
        item.require_image()
        dest = artifact_path(item, directory, "labels")
        path = export_yolo_labels(item, dest, class_ids, overwrite=overwrite)
        if path is None:
            stem = Path(str(item.meta.get("source", "image"))).stem or "unnamed"
            if (dest / f"{stem}.txt").exists():
                raise FileExistsError(f"本次无有效框，已有标注需复核: {dest / stem}.txt")
        return item.with_(artifacts={**item.artifacts, "labels": str(path) if path else None})

    return _run


def write_image(path: Path, img: np.ndarray) -> None:
    """兼容 Windows 中文路径，编码或写入失败时抛出异常。"""
    ext = Path(path).suffix
    success, buf = cv2.imencode(ext, img)
    if not success:
        raise OSError(f"无法编码图片 {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    buf.tofile(str(path))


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
        canvas = draw_detections(item, draw_labels)
        path = artifact_path(item, out, "vis")
        write_image(path, canvas)
        return item.with_(artifacts={**item.artifacts, _VISUALIZATION_KEY: str(path)})
    return _run
