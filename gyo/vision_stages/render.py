"""共享检测框和统计面板绘制。只用 Pillow 渲染小块文字区域，原图仍为 BGR。"""
from __future__ import annotations

import os
from collections import Counter
from functools import lru_cache
from pathlib import Path
from threading import local

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from vision_core.types import Detection, VisionItem


def _find_font() -> Path | None:
    custom = os.getenv("GYO_FONT")
    candidates = [
        Path(os.getenv("WINDIR", "C:/Windows")) / "Fonts/msyh.ttc",
        Path("/System/Library/Fonts/PingFang.ttc"),
        Path("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"),
        Path("/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc"),
    ]
    if custom:
        candidates.insert(0, Path(custom))
    return next((p for p in candidates if p.is_file()), None)


_FONT = _find_font()
_local = local()
_TEAL = "#006e68"
_INK = "#162f41"
_MUTED = "#536b7c"
_PANEL = "#fafcfd"
PANEL_WIDTH = 320


def _font(size: int):
    # 并行批处理时，每个线程单独持有 FreeType 字体。
    if not hasattr(_local, "fonts"):
        _local.fonts = {}
    if size not in _local.fonts:
        if _FONT is None:
            font = ImageFont.load_default(size=size)
        else:
            font = ImageFont.truetype(str(_FONT), size, layout_engine=ImageFont.Layout.BASIC)
        _local.fonts[size] = font
    return _local.fonts[size]


def _fit(text: str, font, width: int) -> str:
    text = " ".join(text.split())[:256]
    if font.getlength(text) <= width:
        return text
    lo, hi = 0, len(text)
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if font.getlength(text[:mid] + "...") <= width:
            lo = mid
        else:
            hi = mid - 1
    return text[:lo] + "..." if lo else ""


@lru_cache(maxsize=256)
def _tag(label: str, score: str, width: int) -> np.ndarray | None:
    font = _font(14)
    if width < font.getlength(score) + 12:
        return None
    name = _fit(label, font, width - 12 - (font.getlength(" " + score) if score else 0))
    text = f"{name} {score}".strip()
    if not text:
        return None
    tag = Image.new("RGB", (min(width, round(font.getlength(text)) + 12), 24), _TEAL)
    ImageDraw.Draw(tag).text((6, 11), text, font=font, anchor="lm", fill="white")
    return cv2.cvtColor(np.asarray(tag), cv2.COLOR_RGB2BGR)


def draw_detections(item: VisionItem, draw_labels: bool = True, *,
                    include_report: bool = False) -> np.ndarray:
    """报告和单图共享框与标签，直接在最终画布上绘制，避免多复制一张原图。"""
    image = item.require_image()
    h, w = image.shape[:2]
    visible = [(det, box) for det in item.detections if (box := det.pixel_box(w, h)) is not None]
    if include_report:
        panel = report_panel(image, [det for det, _ in visible])
        ph, pw = panel.shape[:2]
        result = np.empty((max(h, ph), w + pw, 3), dtype=np.uint8)
        result[h:, :w] = (240, 240, 240)
        result[:ph, w:] = panel
        result[ph:, w:] = panel[-1, 0]
    else:
        result = np.empty((h, w, 3), dtype=np.uint8)
    canvas = result[:h, :w]
    if image.ndim == 2:
        cv2.cvtColor(image, cv2.COLOR_GRAY2BGR, dst=canvas)
    else:
        np.copyto(canvas, image)
    for det, box in visible:
        x1, y1, x2, y2 = box
        # 在框内画线，避免 OpenCV 闭区间终点多画一行或一列。
        roi = canvas[y1:y2, x1:x2]
        cv2.rectangle(roi, (0, 0), (x2 - x1 - 1, y2 - y1 - 1), (155, 181, 0), 2)
        if not draw_labels or h < 24:
            continue
        tag = _tag(det.label, "" if det.is_proposal else f"{det.score:.2f}", min(w, 320))
        if tag is None:
            continue
        th, tw = tag.shape[:2]
        x = min(x1, w - tw)
        # 优先放在框外，贴顶时移到下方；满高目标只能放在框内。
        y = y1 - th if y1 >= th else (y2 if y2 + th <= h else min(y1, h - th))
        canvas[y:y + th, x:x + tw] = tag
    return result


def report_panel(image: np.ndarray, detections: list[Detection]) -> np.ndarray:
    h, w = image.shape[:2]
    channels = 1 if image.ndim == 2 else image.shape[2]
    counts = Counter(d.label for d in detections)
    scores = [d.score for d in detections if not d.is_proposal]
    total = len(detections)
    avg = f"{sum(scores) / len(scores):.1%}" if scores else "--"
    span = f"{min(scores):.1%} – {max(scores):.1%}" if scores else "--"
    rows = counts.most_common(10)
    if len(counts) > len(rows):
        rows.append(("其他类别" if _FONT else "Other classes", total - sum(n for _, n in rows)))
    return _panel(w, h, channels, total, len(counts), avg, span, tuple(rows), total - len(scores))


@lru_cache(maxsize=8)
def _panel(w, h, channels, total, classes, avg, span, rows, proposals) -> np.ndarray:
    # 仅缓存有内容的区域，避免高分辨率图片长期占用内存。
    panel = Image.new("RGB", (PANEL_WIDTH, max(360, 306 + len(rows) * 48)), _PANEL)
    draw = ImageDraw.Draw(panel)
    zh = _FONT is not None

    def text(x, y, value, size=15, color=_INK, anchor="lm"):
        draw.text((x, y), value, fill=color, font=_font(size), anchor=anchor)

    def rule(y):
        draw.line((24, y, 296, y), fill="#dae4e9")

    text(24, 37, "检测报告" if zh else "Detection report", 23)
    unit = "通道" if zh else "channels"
    text(24, 73, f"{w} × {h} px    ·    {channels} {unit}", 14, _MUTED)
    rule(98)
    labels = ("框数", "类别数", "平均置信度") if zh else ("Boxes", "Classes", "Mean score")
    if proposals and proposals == total:
        labels = ("候选框", "类别数", "检测方法") if zh else ("Proposals", "Classes", "Method")
        avg = "轮廓" if zh else "Contour"
    for x, label, val in zip((24, 111, 198), labels, (str(total), str(classes), avg)):
        text(x, 126, label, 14, _MUTED)
        text(x, 161, val, 24 if len(val) <= 6 else 17, _TEAL)
    if proposals:
        note = (f"{proposals} 个轮廓候选框不计入置信度" if zh
                else f"{proposals} proposals excluded from scores")
        text(24, 202, note, 14, _MUTED)
    else:
        text(24, 202, "置信度范围" if zh else "Score range", 14, _MUTED)
        text(296, 202, span, 14, _INK, "rm")
    rule(228)
    text(24, 257, "类别分布" if zh else "Class distribution", 17)
    if not rows:
        text(24, 303, "未检测到目标" if zh else "No objects detected", 15, _MUTED)
    for i, (label, count) in enumerate(rows):
        y = 294 + 48 * i
        text(24, y, _fit(label, _font(15), 158))
        text(296, y, f"{count}   ·   {count / total:.1%}", 14, _MUTED, "rm")
        draw.rounded_rectangle((24, y + 16, 296, y + 21), 3, fill="#dfeaec")
        end = 24 + max(1, round(272 * count / total))
        draw.rounded_rectangle((24, y + 16, end, y + 21), 3, fill=_TEAL)
    return cv2.cvtColor(np.asarray(panel), cv2.COLOR_RGB2BGR)
