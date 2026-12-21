"""测试新节点：report / crop_detections / mask。"""
from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np
import pytest

import vision_stages  # noqa: F401  触发所有 stage 注册

from vision_core import from_config
from vision_core.pipeline import Pipeline
from vision_core.stage import build
from vision_core.types import Detection, VisionItem


def _img_with_shapes():
    img = np.full((300, 400, 3), 240, dtype=np.uint8)
    img[30:120, 30:180] = (30, 30, 30)    # 150x90
    img[180:270, 250:370] = (10, 10, 10)  # 120x90
    return img


class TestReport:
    def test_report_creates_file(self, tmp_path):
        out = tmp_path / "report.jpg"
        stg = build("report", out=str(out))
        item = VisionItem(
            image=_img_with_shapes(),
            detections=(
                Detection(box=(30, 30, 180, 120), label="rect", score=0.95),
                Detection(box=(250, 180, 370, 270), label="rect", score=0.87),
            ),
        )
        result = stg(item)
        assert "report" in result.artifacts
        assert Path(result.artifacts["report"]).exists()

    def test_report_no_detections(self, tmp_path):
        out = tmp_path / "empty_report.jpg"
        stg = build("report", out=str(out))
        item = VisionItem(image=_img_with_shapes())
        result = stg(item)
        assert "report" in result.artifacts
        # 零检测也应生成报告
        report_file = Path(result.artifacts["report"])
        assert report_file.exists()
        assert report_file.stat().st_size > 1000

    def test_report_no_image(self):
        stg = build("report")
        with pytest.raises(ValueError, match="无图像"):
            stg(VisionItem())

    def test_report_preserves_data(self, tmp_path):
        stg = build("report", out=tmp_path / "report_preserve.jpg")
        meta = {"batch": "test-01"}
        dets = (Detection(box=(0, 0, 10, 10), label="obj", score=1.0),)
        item = VisionItem(image=_img_with_shapes(), meta=meta, detections=dets)
        result = stg(item)
        assert result.meta["batch"] == "test-01"
        assert len(result.detections) == 1


class TestCropDetections:
    def test_crops_created(self, tmp_path):
        stg = build("crop_detections", out_dir=str(tmp_path), padding=5)
        dets = (
            Detection(box=(30, 30, 180, 120), label="shape_a", score=0.9),
            Detection(box=(250, 180, 370, 270), label="shape_b", score=0.8),
        )
        item = VisionItem(image=_img_with_shapes(), detections=dets)
        result = stg(item)
        crops = result.artifacts.get("crops", [])
        assert len(crops) == 2
        for p in crops:
            assert Path(p).exists()

    def test_crops_empty_detections(self, tmp_path):
        stg = build("crop_detections", out_dir=str(tmp_path))
        item = VisionItem(image=_img_with_shapes())
        result = stg(item)
        assert result.artifacts.get("crops") == []

    def test_crops_min_side_filter(self, tmp_path):
        stg = build("crop_detections", out_dir=str(tmp_path), min_side=100)
        # 一个目标 150x90，最短边 90 < 100，应被过滤
        # 另一个 120x90，最短边 90 < 100，应被过滤
        item = VisionItem(
            image=_img_with_shapes(),
            detections=(
                Detection(box=(30, 30, 180, 120), label="big", score=0.9),
                Detection(box=(250, 180, 370, 270), label="big", score=0.9),
            ),
        )
        result = stg(item)
        assert len(result.artifacts.get("crops", [])) == 0

    def test_crops_no_image(self):
        stg = build("crop_detections")
        with pytest.raises(ValueError, match="无图像"):
            stg(VisionItem())

    def test_crops_label_sanitized(self, tmp_path):
        """标签中的特殊字符应被替换为下划线。"""
        stg = build("crop_detections", out_dir=str(tmp_path))
        item = VisionItem(
            image=_img_with_shapes(),
            detections=(Detection(box=(50, 50, 100, 100), label="cat/dog!?", score=0.9),),
        )
        result = stg(item)
        crops = result.artifacts.get("crops", [])
        assert len(crops) == 1
        filename = Path(crops[0]).name
        assert "/" not in filename  # 已清理
        assert "!" not in filename


class TestMask:
    def test_mask_created(self, tmp_path):
        out = tmp_path / "mask.png"
        stg = build("mask", out=str(out))
        item = VisionItem(
            image=_img_with_shapes(),
            detections=(
                Detection(box=(30, 30, 180, 120), label="obj", score=1.0),
                Detection(box=(250, 180, 370, 270), label="obj", score=1.0),
            ),
        )
        result = stg(item)
        assert "mask" in result.artifacts
        mask_file = Path(result.artifacts["mask"])
        assert mask_file.exists()

        # 验证掩码尺寸与图像一致，且框内为白色
        mask_img = cv2.imread(str(mask_file), cv2.IMREAD_GRAYSCALE)
        assert mask_img.shape == (300, 400)
        assert mask_img[60, 60] == 255   # 框内
        assert mask_img[0, 0] == 0       # 背景

    def test_mask_no_detections(self, tmp_path):
        out = tmp_path / "empty_mask.png"
        stg = build("mask", out=str(out))
        item = VisionItem(image=_img_with_shapes())
        result = stg(item)
        mask_file = Path(result.artifacts["mask"])
        assert mask_file.exists()
        mask_img = cv2.imread(str(mask_file), cv2.IMREAD_GRAYSCALE)
        assert mask_img.sum() == 0  # 全黑

    def test_mask_no_image(self):
        stg = build("mask")
        with pytest.raises(ValueError, match="无图像"):
            stg(VisionItem())

    def test_mask_custom_fill(self, tmp_path):
        out = tmp_path / "mask_custom.png"
        stg = build("mask", out=str(out), fill_value=128)
        item = VisionItem(
            image=_img_with_shapes(),
            detections=(Detection(box=(30, 30, 180, 120), label="obj", score=1.0),),
        )
        result = stg(item)
        mask_img = cv2.imread(str(result.artifacts["mask"]), cv2.IMREAD_GRAYSCALE)
        assert mask_img[60, 60] == 128  # 自定义填充值


class TestAdvancedIntegration:
    def test_report_crop_mask_chain(self, tmp_path):
        """report + crop_detections + mask 串联测试。"""
        cfg = {
            "pipeline": [
                {"resize": {"max_side": 320}},
                {"contour_propose": {"min_area": 100}},
                {"report": {"out": str(tmp_path / "report.jpg")}},
                {"crop_detections": {"out_dir": str(tmp_path / "crops")}},
                {"mask": {"out": str(tmp_path / "mask.png")}},
            ]
        }
        pipe = from_config(cfg)
        item = VisionItem(image=_img_with_shapes(), meta={"source": "test"})
        result = pipe.run(item)
        assert len(result.detections) >= 1
        assert "report" in result.artifacts
        assert "crops" in result.artifacts
        assert "mask" in result.artifacts

    def test_visualize_report_diff(self, tmp_path):
        """对比 visualize 和 report 的输出——report 应生成更大/更丰富的图。"""
        base_img = _img_with_shapes()
        dets = (
            Detection(box=(30, 30, 180, 120), label="obj", score=0.9),
            Detection(box=(250, 180, 370, 270), label="obj", score=0.8),
        )

        vis_out = tmp_path / "vis.jpg"
        vis_stg = build("visualize", out=str(vis_out))
        vis_result = vis_stg(VisionItem(image=base_img, detections=dets))
        vis_size = Path(vis_result.artifacts["visualization"]).stat().st_size

        rpt_out = tmp_path / "rpt.jpg"
        rpt_stg = build("report", out=str(rpt_out))
        rpt_result = rpt_stg(VisionItem(image=base_img, detections=dets))
        rpt_size = Path(rpt_result.artifacts["report"]).stat().st_size

        # report 有统计面板，文件应大于纯 visualize
        assert rpt_size > vis_size
