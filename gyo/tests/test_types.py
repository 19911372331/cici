"""VisionItem 核心数据协议测试。"""
from __future__ import annotations

import numpy as np
import pytest

from vision_core.types import Detection, VisionItem


class TestDetection:
    def test_basic(self):
        d = Detection(box=(1, 2, 100, 200), label="cat", score=0.95)
        assert d.box == (1, 2, 100, 200)
        assert d.label == "cat"
        assert d.score == 0.95
        assert d.score < 1.0

    def test_frozen(self):
        d = Detection(box=(0, 0, 10, 10), label="obj", score=1.0)
        with pytest.raises(AttributeError):
            d.label = "new"  # type: ignore[misc]


class TestVisionItem:
    def test_empty(self):
        item = VisionItem()
        assert item.image is None
        assert item.meta == {}
        assert item.detections == ()
        assert item.artifacts == {}

    def test_with_image(self):
        img = np.zeros((100, 200, 3), dtype=np.uint8)
        item = VisionItem(image=img)
        assert item.image.shape == (100, 200, 3)

    def test_with_detections(self):
        dets = (Detection(box=(0, 0, 50, 50), label="a", score=0.9),)
        item = VisionItem(detections=dets)
        assert len(item.detections) == 1

    def test_with_detections_immutable(self):
        item = VisionItem()
        item2 = item.with_(detections=(Detection(box=(0, 0, 1, 1), label="x", score=1.0),))
        assert len(item.detections) == 0  # 原始不变
        assert len(item2.detections) == 1  # 新实例有检测结果

    def test_with_meta_immutable(self):
        item = VisionItem(meta={"source": "a.jpg"})
        item2 = item.with_(meta={**item.meta, "scale": 0.5})
        assert "scale" not in item.meta
        assert item2.meta["scale"] == 0.5

    def test_require_image_ok(self):
        img = np.ones((10, 10, 3), dtype=np.uint8)
        item = VisionItem(image=img)
        assert item.require_image() is img

    def test_require_image_raises(self):
        item = VisionItem()
        with pytest.raises(ValueError, match="无图像"):
            item.require_image()

    def test_artifacts_passthrough(self):
        item = VisionItem(artifacts={"vis": "/tmp/out.jpg"})
        item2 = item.with_(detections=(Detection(box=(0, 0, 1, 1), label="x", score=1.0),))
        assert item2.artifacts["vis"] == "/tmp/out.jpg"
