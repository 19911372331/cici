"""标注辅助：把流水线产出的候选框导出为 YOLO 标注格式。

形成 采集 -> 预标注(自动打框) -> 人工修正 -> 训练 的数据闭环：
用当前流水线对 data/raw 批量预标注，导入标注工具(labelImg/CVAT)修正后
即可直接训练 YOLO，训练出的新模型又反过来提升预标注质量。
"""
from __future__ import annotations

from pathlib import Path
from tempfile import NamedTemporaryFile

from vision_core.types import VisionItem


def validate_class_ids(class_ids: dict[str, int] | None) -> None:
    if class_ids is not None and (not isinstance(class_ids, dict) or any(
        not isinstance(label, str) or type(idx) is not int or idx < 0
        for label, idx in class_ids.items()
    )):
        raise ValueError("YOLO 类别名称必须是字符串，类别编号必须是非负整数")


def export_yolo_labels(item: VisionItem, out_dir: str | Path,
                       class_ids: dict[str, int] | None = None, *,
                       overwrite: bool = False) -> Path | None:
    """YOLO 单行格式: <class_id> <cx> <cy> <w> <h>（均为 0~1 归一化）"""
    if not isinstance(overwrite, bool):
        raise TypeError("overwrite 必须是布尔值")
    if item.image is None:
        return None
    valid = item.visible_detections()
    if not valid:
        return None
    if class_ids is None:
        class_ids = {"object": 0}
    validate_class_ids(class_ids)
    unknown = {det.label for det in valid} - class_ids.keys()
    if unknown:
        raise ValueError(f"未配置 YOLO 类别: {', '.join(sorted(unknown))}")
    h, w = item.image.shape[:2]
    stem = Path(str(item.meta.get("source", "image"))).stem or "unnamed"
    out = Path(out_dir) / f"{stem}.txt"
    lines = []
    for det in valid:
        x1, y1, x2, y2 = det.box
        cx, cy = (x1 + x2) / 2 / w, (y1 + y2) / 2 / h
        bw, bh = (x2 - x1) / w, (y2 - y1) / h
        if round(bw, 6) > 0 and round(bh, 6) > 0:
            lines.append(f"{class_ids[det.label]} {cx:.6f} {cy:.6f} {bw:.6f} {bh:.6f}")
    if not lines:
        return None
    text = "\n".join(lines)
    out.parent.mkdir(parents=True, exist_ok=True)
    if not overwrite:
        try:
            with out.open("x", encoding="utf-8") as f:
                f.write(text)
        except FileExistsError:
            if out.read_text(encoding="utf-8").strip() != text:
                raise FileExistsError(f"已有不同标注，保留原文件: {out}") from None
    else:
        # 显式更新时先写同目录临时文件，避免写入失败截断已有标注。
        temp_file = NamedTemporaryFile(mode="w", dir=out.parent, encoding="utf-8", delete=False)
        temp = Path(temp_file.name)
        try:
            with temp_file as f:
                f.write(text)
            temp.replace(out)
        finally:
            temp.unlink(missing_ok=True)
    return out
