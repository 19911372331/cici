"""数据工具测试。"""
from __future__ import annotations

import numpy as np
import pytest

from vision_core.types import Detection, VisionItem
from vision_data.annotate import export_yolo_labels


class TestAnnotate:
    def test_export_empty_detections(self):
        item = VisionItem(image=np.zeros((100, 100, 3), dtype=np.uint8))
        result = export_yolo_labels(item, "/tmp/out")
        assert result is None

    def test_export_no_image(self):
        item = VisionItem(detections=(Detection(box=(0, 0, 10, 10), label="obj", score=1.0),))
        result = export_yolo_labels(item, "/tmp/out")
        assert result is None

    def test_export_empty_class_ids_not_overwritten(self):
        """空字典 {} 不应被默认值覆盖。"""
        img = np.zeros((100, 100, 3), dtype=np.uint8)
        dets = (Detection(box=(10, 10, 50, 50), label="custom", score=1.0),)
        item = VisionItem(image=img, detections=dets, meta={"source": "test.jpg"})
        result = export_yolo_labels(item, "/tmp/out", class_ids={})
        assert result is not None
        text = result.read_text()
        # class_ids={} 时 get(det.label, 0) 返回 0
        assert text.startswith("0 ")

    def test_export_normalized_coords(self):
        img = np.zeros((100, 200, 3), dtype=np.uint8)  # h=100, w=200
        dets = (Detection(box=(10, 20, 110, 70), label="obj", score=1.0),)
        item = VisionItem(image=img, detections=dets, meta={"source": "test.jpg"})
        result = export_yolo_labels(item, "/tmp/out", class_ids={"obj": 2})
        assert result is not None
        parts = result.read_text().strip().split()
        assert parts[0] == "2"  # class_id
        cx, cy, bw, bh = map(float, parts[1:])
        assert 0.0 <= cx <= 1.0
        assert 0.0 <= cy <= 1.0
        assert 0.0 < bw <= 1.0
        assert 0.0 < bh <= 1.0
