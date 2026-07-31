"""高级创新节点：诊断报告、目标裁切、掩码生成。

这些节点为流水线提供自省与数据利用能力，不是算法必须，但让开发体验大幅提升。
"""
from __future__ import annotations

from collections import Counter
from pathlib import Path

import cv2
import numpy as np

from vision_core.stage import register, Stage
from vision_core.types import Detection, VisionItem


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

        h, w = item.image.shape[:2]

        # ── 统计 ──
        total = len(item.detections)
        label_counts: dict[str, int] = {}
        confs: list[float] = []
        for d in item.detections:
            label_counts[d.label] = label_counts.get(d.label, 0) + 1
            confs.append(d.score)
        avg_conf = sum(confs) / len(confs) if confs else 0.0
        max_conf = max(confs) if confs else 0.0
        min_conf = min(confs) if confs else 0.0

        # ── 画布：左图 + 右统计面板 ──
        panel_w = 320  # 右侧统计面板宽度
        canvas_h = max(h, 360)
        canvas = np.full((canvas_h, w + panel_w, 3), 245, dtype=np.uint8)

        # 左半：原图 + 检测框
        left = canvas[:h, :w]
        np.copyto(left, item.image)
        for det in item.detections:
            x1, y1, x2, y2 = map(int, det.box)
            x1, y1 = max(0, x1), max(0, y1)
            x2, y2 = min(w, x2), min(h, y2)
            cv2.rectangle(left, (x1, y1), (x2, y2), (0, 180, 0), 2)
            label = f"{det.label} {det.score:.2f}"
            (tw, th), _ = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, 0.45, 1)
            # 标签底色
            cv2.rectangle(left, (x1, y1 - th - 4), (x1 + tw + 4, y1), (0, 180, 0), -1)
            cv2.putText(left, label, (x1 + 2, y1 - 2),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.45, (255, 255, 255), 1)

        # 右半：统计面板
        right = canvas[:canvas_h, w:]
        y_cursor = 20
        line_h = 24

        def _text(text: str, color=(40, 40, 40), scale: float = 0.5):
            nonlocal y_cursor
            cv2.putText(right, text, (12, y_cursor),
                        cv2.FONT_HERSHEY_SIMPLEX, scale, color, 1)
            y_cursor += line_h

        def _sep():
            nonlocal y_cursor
            cv2.line(right, (8, y_cursor), (panel_w - 8, y_cursor), (200, 200, 200), 1)
            y_cursor += 8

        _text("📊 检测报告", (0, 0, 0), 0.55)
        _sep()
        _text(f"图片: {w}×{h}")
        _text(f"通道: {item.image.shape[2] if item.image.ndim == 3 else 1}")
        _sep()
        _text(f"目标总数: {total}", (0, 100, 0))
        if confs:
            _text(f"置信度: {min_conf:.2f} ~ {max_conf:.2f}")
            _text(f"平均置信度: {avg_conf:.2f}")
        _sep()

        if label_counts:
            _text("类别分布:", (0, 0, 100))
            for label, cnt in sorted(label_counts.items(), key=lambda x: -x[1]):
                bar_w = int(180 * cnt / max(label_counts.values()))
                cv2.rectangle(right, (12, y_cursor - 6),
                              (12 + bar_w, y_cursor + 4), (0, 180, 0), -1)
                _text(f"  {label}: {cnt}", (0, 100, 0))

        # ── 落盘 ──
        out.parent.mkdir(parents=True, exist_ok=True)
        cv2.imwrite(str(out), canvas)
        return item.with_(artifacts={**item.artifacts, "report": str(out)})

    return _run


# ──────────────────────────────────────────────
#  2. crop_detections — 裁切检测目标
# ──────────────────────────────────────────────


@register("crop_detections")
def crop_detections(out_dir: str | Path = "outputs/crops",
                    padding: int = 0,
                    min_side: int = 0) -> Stage:
    """将每个检测目标裁切为独立图片，存入 out_dir。

    Args:
        out_dir: 输出目录
        padding: 边框向外扩展的像素
        min_side: 裁切后最短边低于此值则丢弃（过滤过小目标）
    """
    out_dir = Path(out_dir)

    def _run(item: VisionItem) -> VisionItem:
        if item.image is None:
            raise ValueError("crop_detections: 无图像")
        h, w = item.image.shape[:2]
        out_dir.mkdir(parents=True, exist_ok=True)

        crop_paths: list[str] = []
        for i, det in enumerate(item.detections):
            x1, y1, x2, y2 = map(int, det.box)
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
            path = out_dir / filename
            cv2.imwrite(str(path), crop)
            crop_paths.append(str(path))

        return item.with_(artifacts={**item.artifacts, "crops": crop_paths})

    return _run


# ──────────────────────────────────────────────
#  3. mask — 从检测框生成二值掩码
# ──────────────────────────────────────────────


@register("mask")
def mask(out: str | Path = "outputs/mask.png",
         fill_value: int = 255) -> Stage:
    """生成与输入图像同尺寸的二值掩码：框内白色，背景黑色。

    可用于分割训练标注、ROI 提取或可视化叠加。
    """
    out = Path(out)

    def _run(item: VisionItem) -> VisionItem:
        if item.image is None:
            raise ValueError("mask: 无图像")
        h, w = item.image.shape[:2]
        mask_img = np.zeros((h, w), dtype=np.uint8)

        for det in item.detections:
            x1, y1, x2, y2 = map(int, det.box)
            x1, y1 = max(0, x1), max(0, y1)
            x2, y2 = min(w, x2), min(h, y2)
            mask_img[y1:y2, x1:x2] = fill_value

        out.parent.mkdir(parents=True, exist_ok=True)
        cv2.imwrite(str(out), mask_img)
        return item.with_(artifacts={**item.artifacts, "mask": str(out)})

    return _run
