"""高级创新节点：诊断报告、目标裁切、掩码生成。

这些节点为流水线提供自省与数据利用能力，不是算法必须，但让开发体验大幅提升。
"""
from __future__ import annotations

from pathlib import Path

import numpy as np

from vision_core.stage import register, Stage
from vision_core.types import VisionItem
from .io import artifact_path, write_image
from .render import draw_detections


# ──────────────────────────────────────────────
#  1. report — 综合诊断报告
# ──────────────────────────────────────────────


@register("report")
def report(out: str | Path = "outputs/report.jpg") -> Stage:
    """生成诊断报告图：检测结果 + 统计分析 + 运行信息。

    这是纯粹的诊断工具，不修改 item 的检测数据，
    仅把报告输出路径记入 artifacts["report"]。
    """
    out = Path(out)

    def _run(item: VisionItem) -> VisionItem:
        if item.image is None:
            raise ValueError("report: 无图像")

        canvas = draw_detections(item, include_report=True)
        path = artifact_path(item, out, "report")
        write_image(path, canvas)
        return item.with_(artifacts={**item.artifacts, "report": str(path)})

    return _run


# ──────────────────────────────────────────────
#  2. crop_detections — 裁切检测目标
# ──────────────────────────────────────────────


@register("crop_detections", check_factory=True)
def crop_detections(out_dir: str | Path = "outputs/crops",
                    padding: int = 0,
                    min_side: int = 0) -> Stage:
    """将每个检测目标裁切为独立图片，存入 out_dir。

    Args:
        out_dir: 输出目录
        padding: 边框向外扩展的像素
        min_side: 裁切后最短边低于此值则丢弃（过滤过小目标）
    """
    if any(type(v) is not int or v < 0 for v in (padding, min_side)):
        raise ValueError("crop_detections: padding 和 min_side 必须是非负整数")
    out_dir = Path(out_dir)

    def _run(item: VisionItem) -> VisionItem:
        if item.image is None:
            raise ValueError("crop_detections: 无图像")
        h, w = item.image.shape[:2]
        directory = artifact_path(item, out_dir, "crops")
        directory.mkdir(parents=True, exist_ok=True)

        crop_paths: list[str] = []
        for i, det in enumerate(item.detections):
            box = det.pixel_box(w, h)
            if box is None:
                continue
            x1, y1, x2, y2 = box
            # 扩展 padding
            x1 = max(0, x1 - padding)
            y1 = max(0, y1 - padding)
            x2 = min(w, x2 + padding)
            y2 = min(h, y2 + padding)

            side = min(x2 - x1, y2 - y1)
            if min_side > 0 and side < min_side:
                continue

            crop = item.image[y1:y2, x1:x2]
            if crop.size == 0:
                continue

            safe_label = "".join(c if c.isalnum() or c in '-_' else '_' for c in det.label)
            filename = f"{i:04d}_{safe_label}.jpg"
            path = directory / filename
            write_image(path, crop)
            crop_paths.append(str(path))

        return item.with_(artifacts={**item.artifacts, "crops": crop_paths})

    return _run


# ──────────────────────────────────────────────
#  3. mask — 从检测框生成二值掩码
# ──────────────────────────────────────────────


@register("mask", check_factory=True)
def mask(out: str | Path = "outputs/mask.png",
         fill_value: int = 255) -> Stage:
    """生成与输入图像同尺寸的二值掩码：框内白色，背景黑色。

    可用于分割训练标注、ROI 提取或可视化叠加。
    """
    if type(fill_value) is not int or not 0 <= fill_value <= 255:
        raise ValueError("mask: fill_value 必须是 0 到 255 之间的整数")
    out = Path(out)

    def _run(item: VisionItem) -> VisionItem:
        if item.image is None:
            raise ValueError("mask: 无图像")
        h, w = item.image.shape[:2]
        mask_img = np.zeros((h, w), dtype=np.uint8)

        for det in item.detections:
            box = det.pixel_box(w, h)
            if box is None:
                continue
            x1, y1, x2, y2 = box
            mask_img[y1:y2, x1:x2] = fill_value

        path = artifact_path(item, out, "mask")
        write_image(path, mask_img)
        return item.with_(artifacts={**item.artifacts, "mask": str(path)})

    return _run
