"""数据工具测试。"""
from __future__ import annotations

import numpy as np
import pytest

from vision_core.types import Detection, VisionItem
from vision_data.annotate import export_yolo_labels


class TestAnnotate:
    @pytest.mark.parametrize("value", [-1, 1.5, True, "1"])
    def test_invalid_id(self, tmp_path, value):
        item = VisionItem(image=np.zeros((10, 10), np.uint8),
                          detections=(Detection((0, 0, 3, 4), "a", 1),))
        with pytest.raises(ValueError, match="非负整数"):
            export_yolo_labels(item, tmp_path, {"a": value})
        assert not list(tmp_path.iterdir())

    def test_overwrite_must_be_explicit(self, tmp_path):
        item = VisionItem(image=np.zeros((10, 10), np.uint8),
                          detections=(Detection((0, 0, 3, 4), "object", 1),))
        path = tmp_path / "image.txt"
        path.write_text("manual")
        with pytest.raises(FileExistsError):
            export_yolo_labels(item, tmp_path)
        with pytest.raises(TypeError):
            export_yolo_labels(item, tmp_path, overwrite="false")
        assert path.read_text() == "manual"
        export_yolo_labels(item, tmp_path, overwrite=True)
        assert path.read_text().startswith("0 0.150000")
        assert list(tmp_path.iterdir()) == [path]

    def test_export_empty_detections(self):
        item = VisionItem(image=np.zeros((100, 100, 3), dtype=np.uint8))
        result = export_yolo_labels(item, "/tmp/out")
        assert result is None

    def test_export_no_image(self):
        item = VisionItem(detections=(Detection(box=(0, 0, 10, 10), label="obj", score=1.0),))
        result = export_yolo_labels(item, "/tmp/out")
        assert result is None

    @pytest.mark.parametrize("mapping", [{}, None, {"other": 1}])
    def test_unknown_class_preserves_existing_labels(self, tmp_path, mapping):
        img = np.zeros((100, 100, 3), dtype=np.uint8)
        dets = (Detection(box=(10, 10, 50, 50), label="custom", score=1.0),)
        item = VisionItem(image=img, detections=dets, meta={"source": "test.jpg"})
        existing = tmp_path / "test.txt"
        existing.write_text("previous")
        with pytest.raises(ValueError, match="custom"):
            export_yolo_labels(item, tmp_path, class_ids=mapping)
        assert existing.read_text() == "previous"

    def test_export_normalized_coords(self, tmp_path):
        img = np.zeros((100, 200, 3), dtype=np.uint8)  # h=100, w=200
        dets = (Detection(box=(10, 20, 110, 70), label="obj", score=1.0),)
        item = VisionItem(image=img, detections=dets, meta={"source": "test.jpg"})
        result = export_yolo_labels(item, tmp_path, class_ids={"obj": 2})
        assert result is not None
        parts = result.read_text().strip().split()
        assert parts[0] == "2"  # class_id
        cx, cy, bw, bh = map(float, parts[1:])
        assert 0.0 <= cx <= 1.0
        assert 0.0 <= cy <= 1.0
        assert 0.0 < bw <= 1.0
        assert 0.0 < bh <= 1.0
