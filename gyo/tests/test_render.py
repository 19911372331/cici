"""检测结果在不同输出格式中的边界和像素一致性。"""
import cv2
import numpy as np
import pytest

import vision_stages  # noqa: F401
from vision_core import Detection, VisionItem, build
from vision_data.annotate import export_yolo_labels
from vision_stages.io import _imread_unicode
from vision_stages.render import draw_detections, report_panel


@pytest.mark.parametrize("box", [
    (-8, 1, -2, 7), (1, -7, 5, -1), (20, 10, 21, 11),
    (5, 1, 4, 4), (0, 0, 0, 1), (2, 3, 4, 3),
    (float("nan"), 1, 3, 4), (1, 1, float("inf"), 4),
])
def test_invisible_box_skipped_in_all_outputs(tmp_path, box):
    image = np.full((12, 18, 3), 100, np.uint8)
    item = VisionItem(image=image, detections=(Detection(box, "object", 1),))
    assert np.array_equal(draw_detections(item), image)
    assert np.array_equal(draw_detections(item, include_report=True),
                          draw_detections(VisionItem(image=image), include_report=True))
    result = build("mask", out=tmp_path / "mask.png")(item)
    assert not _imread_unicode(result.artifacts["mask"]).any()
    result = build("crop_detections", out_dir=tmp_path, padding=10)(item)
    assert result.artifacts["crops"] == []
    assert export_yolo_labels(item, tmp_path) is None


def test_fractional_box_mask_crop_outline_and_labels(tmp_path):
    image = np.zeros((10, 20, 3), np.uint8)
    item = VisionItem(image=image, detections=(Detection((-1.2, 1.2, 4.1, 3.8), "object", 1),))
    mask = build("mask", out=tmp_path / "m.png")(item)
    pixels = _imread_unicode(mask.artifacts["mask"], cv2.IMREAD_GRAYSCALE)
    assert np.count_nonzero(pixels) == 15
    assert np.all(pixels[1:4, :5] == 255)
    result = build("crop_detections", out_dir=tmp_path)(item)
    assert _imread_unicode(result.artifacts["crops"][0]).shape[:2] == (3, 5)
    canvas = draw_detections(item, draw_labels=False)
    assert not np.any(canvas[pixels == 0])
    assert canvas[1, 0].any() and canvas[3, 4].any()
    label = export_yolo_labels(item, tmp_path)
    parts = label.read_text().split()
    assert list(map(float, parts[1:])) == pytest.approx([2.05 / 20, 2.5 / 10, 4.1 / 20, 2.6 / 10])
    assert not image.any()


@pytest.mark.parametrize("h,w", [(1, 1), (23, 50), (24, 100), (28, 120), (60, 160)])
def test_label_near_right_edge(tmp_path, h, w):
    gray = np.zeros((h, w), np.uint8)
    item = VisionItem(image=gray, detections=(Detection((w - 1, min(2, h - 1), w + 10, h), "超长标签" * 10, .9),))
    vis = build("visualize", out=tmp_path / "预览.png")(item)
    report = build("report", out=tmp_path / "报告.png")(item)
    preview = _imread_unicode(vis.artifacts["visualization"])
    assert preview.shape == (h, w, 3)
    assert np.array_equal(preview, _imread_unicode(report.artifacts["report"])[:h, :w])
    assert not gray.any()


def test_label_moves_below_top_edge():
    item = VisionItem(image=np.zeros((100, 150, 3), np.uint8),
                      detections=(Detection((138, 0, 150, 30), "右上角", .9),))
    canvas = draw_detections(item)
    assert canvas[30:54, 110:].any()
    assert not canvas[54:].any()


def test_many_classes_and_cached_panel():
    image = np.zeros((80, 80), np.uint8)
    dets = [Detection((0, 0, 1, 1), str(i), .8) for i in range(40)]
    panel = report_panel(image, dets)
    assert 800 < panel.shape[0] < 900
    assert np.array_equal(panel, report_panel(image, dets))
    assert np.count_nonzero(panel[-60:, :, 1] < 180) > 0
