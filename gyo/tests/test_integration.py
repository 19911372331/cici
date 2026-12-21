"""Pipeline 端到端集成测试。"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

import vision_stages  # noqa: F401  注册所有 stage

from vision_core import from_config
from vision_core.types import VisionItem


class TestEndToEnd:
    def test_demo_pipeline(self, tmp_path):
        """demo 模式完整流水线。"""
        cfg = {
            "pipeline": [
                {"load": {}},
                {"resize": {"max_side": 320}},
                {"contour_propose": {"min_area": 100}},
                {"visualize": {"out": tmp_path / "test_e2e.jpg"}},
            ]
        }
        pipe = from_config(cfg)
        img = np.full((480, 640, 3), 240, dtype=np.uint8)
        img[100:200, 100:300] = (30, 30, 30)
        item = VisionItem(image=img, meta={"source": "test"})
        result = pipe.run(item)
        assert len(result.detections) >= 1
        assert "visualization" in result.artifacts
        out_path = Path(result.artifacts["visualization"])
        assert out_path.exists()

    def test_pipeline_no_detections(self):
        """纯色图像不应产生检测结果。"""
        cfg = {
            "pipeline": [
                {"contour_propose": {"min_area": 100}},
            ]
        }
        pipe = from_config(cfg)
        # 纯白图像，无任何目标
        item = VisionItem(image=np.full((100, 100, 3), 255, dtype=np.uint8))
        result = pipe.run(item)
        assert len(result.detections) == 0

    def test_pipeline_metadata_passthrough(self):
        """meta 信息应在流水线中传递。"""
        cfg = {
            "pipeline": [
                {"resize": {"max_side": 640}},
                {"contour_propose": {"min_area": 200}},
            ]
        }
        pipe = from_config(cfg)
        img = np.full((480, 640, 3), 240, dtype=np.uint8)
        img[50:150, 50:150] = (0, 0, 0)
        item = VisionItem(image=img, meta={"batch_id": "test-001"})
        result = pipe.run(item)
        assert result.meta["batch_id"] == "test-001"
        assert result.meta.get("scale") is not None

    def test_multiple_objects(self):
        """多个独立目标都应被检测到。"""
        cfg = {
            "pipeline": [
                {"resize": {"max_side": 640}},
                {"contour_propose": {"min_area": 100}},
            ]
        }
        pipe = from_config(cfg)
        img = np.full((300, 400, 3), 240, dtype=np.uint8)
        img[20:80, 20:80] = (0, 0, 0)      # 60x60
        img[150:250, 280:380] = (10, 10, 10)  # 100x100
        img[200:280, 50:100] = (5, 5, 5)      # 80x50
        item = VisionItem(image=img)
        result = pipe.run(item)
        assert len(result.detections) >= 2
