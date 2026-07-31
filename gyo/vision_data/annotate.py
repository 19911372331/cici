"""标注辅助：把流水线产出的候选框导出为 YOLO 标注格式。

形成 采集 -> 预标注(自动打框) -> 人工修正 -> 训练 的数据闭环：
用当前流水线对 data/raw 批量预标注，导入标注工具(labelImg/CVAT)修正后
即可直接训练 YOLO，训练出的新模型又反过来提升预标注质量。
"""
from __future__ import annotations

from pathlib import Path

from vision_core.types import VisionItem


def export_yolo_labels(item: VisionItem, out_dir: str | Path,
                       class_ids: dict[str, int] | None = None) -> Path | None:
    """YOLO 单行格式: <class_id> <cx> <cy> <w> <h>（均为 0~1 归一化）"""
    if item.image is None or not item.detections:
        return None
    if class_ids is None:
        class_ids = {"object": 0}
    h, w = item.image.shape[:2]
    stem = Path(str(item.meta.get("source", "image"))).stem or "unnamed"
    out = Path(out_dir) / f"{stem}.txt"
    out.parent.mkdir(parents=True, exist_ok=True)
    lines = []
    for det in item.detections:
        x1, y1, x2, y2 = det.box
        cx, cy = (x1 + x2) / 2 / w, (y1 + y2) / 2 / h
        bw, bh = (x2 - x1) / w, (y2 - y1) / h
        lines.append(f"{class_ids.get(det.label, 0)} {cx:.6f} {cy:.6f} {bw:.6f} {bh:.6f}")
    out.write_text("\n".join(lines), encoding="utf-8")
    return out