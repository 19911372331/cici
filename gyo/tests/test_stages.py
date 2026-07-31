"""视觉流水线 Stage 单元测试。"""
from __future__ import annotations

import numpy as np
import pytest

from vision_core.types import Detection, VisionItem
from vision_stages.classical import contour_propose
from vision_stages.preprocess import grayscale, resize


def _demo_img() -> np.ndarray:
    """480x640 灰度渐变图，中央有一个暗矩形。"""
    img = np.full((480, 640, 3), 200, dtype=np.uint8)
    img[100:300, 200:500] = (30, 30, 30)
    return img


class TestPreprocess:
    def test_resize_noop(self):
        stg = resize(max_side=2000)
        item = VisionItem(image=_demo_img())
        result = stg(item)
        assert result.image.shape == (480, 640, 3)

    def test_resize_downscale(self):
        stg = resize(max_side=320)
        item = VisionItem(image=_demo_img())
        result = stg(item)
        assert result.image.shape[1] <= 320
        assert result.meta["scale"] < 1.0

    def test_resize_updates_meta(self):
        stg = resize(max_side=320)
        item = VisionItem(image=_demo_img())
        result = stg(item)
        assert "width" in result.meta
        assert "height" in result.meta
        assert result.meta["width"] == result.image.shape[1]
        assert result.meta["height"] == result.image.shape[0]

    def test_resize_always_writes_scale(self):
        stg = resize(max_side=2000)
        item = VisionItem(image=_demo_img())
        result = stg(item)
        assert "scale" in result.meta
        assert result.meta["scale"] == 1.0

    def test_resize_invalid_param(self):
        with pytest.raises(ValueError, match="> 0"):
            resize(max_side=0)

        with pytest.raises(ValueError, match="> 0"):
            resize(max_side=-100)

    def test_resize_no_image(self):
        stg = resize()
        with pytest.raises(ValueError, match="无图像"):
            stg(VisionItem())

    def test_grayscale_from_color(self):
        stg = grayscale()
        item = VisionItem(image=_demo_img())
        result = stg(item)
        assert result.image.ndim == 2

    def test_grayscale_idempotent(self):
        import cv2

        stg = grayscale()
        gray = cv2.cvtColor(_demo_img(), cv2.COLOR_BGR2GRAY)
        item = VisionItem(image=gray)
        result = stg(item)
        assert result.image.ndim == 2

    def test_grayscale_no_image(self):
        stg = grayscale()
        with pytest.raises(ValueError, match="无图像"):
            stg(VisionItem())


class TestClassical:
    def test_contour_detects_shapes(self):
        stg = contour_propose(min_area=100)
        item = VisionItem(image=_demo_img())
        result = stg(item)
        assert len(result.detections) >= 1
        for d in result.detections:
            assert d.label == "object"
            x1, y1, x2, y2 = d.box
            assert x2 > x1
            assert y2 > y1

    def test_contour_min_area_filter(self):
        img = np.full((100, 100, 3), 200, dtype=np.uint8)
        img[40:60, 40:60] = (0, 0, 0)  # 20x20 = 400px
        stg = contour_propose(min_area=500)
        item = VisionItem(image=img)
        result = stg(item)
        assert len(result.detections) == 0

    def test_contour_appends_not_replaces(self):
        existing = (Detection(box=(0, 0, 10, 10), label="existing", score=1.0),)
        item = VisionItem(image=_demo_img(), detections=existing)
        stg = contour_propose(min_area=100)
        result = stg(item)
        assert len(result.detections) > len(existing)

    def test_contour_no_image(self):
        stg = contour_propose()
        with pytest.raises(ValueError, match="无图像"):
            stg(VisionItem())
