"""传统候选框与模型检测结果的区别。"""
import numpy as np
import pytest

import main
from vision_core import Detection, VisionItem, build
from vision_stages import render


@pytest.mark.parametrize("background", [0, 255])
def test_auto_handles_both_polarities_and_uniform_images(background):
    img = np.full((100, 160), background, np.uint8)
    stage = build("contour_propose", polarity="auto")
    assert stage(VisionItem(image=img)).detections == ()
    img[15:65, 25:140] = 255 - background
    result = stage(VisionItem(image=img))
    assert len(result.detections) == 1
    assert result.detections[0].box == (25, 15, 140, 65)
    assert "score=1" not in main._result_text(result)
    assert main._inference_response(result, 1)["detections"][0]["is_proposal"]


def test_manual_polarity_for_large_object():
    img = np.zeros((80, 100), np.uint8)
    img[:70] = 255
    result = build("contour_propose", polarity="light")(VisionItem(image=img))
    assert result.detections[0].box == (0, 0, 100, 70)


@pytest.mark.parametrize("params", [{"min_area": -1}, {"polarity": "unknown"}])
def test_invalid_params(params):
    with pytest.raises(ValueError):
        build("contour_propose", **params)


def test_mixed_score_excludes_proposals(monkeypatch):
    item = build("contour_propose")(VisionItem(image=main.demo_image()))
    dets = [*item.detections, Detection((0, 0, 50, 50), "model", .68)]
    monkeypatch.setattr(render, "_panel", lambda *args: args)
    stats = render.report_panel(item.image, dets)
    assert stats[3] == 4 and stats[5] == "68.0%" and stats[-1] == 3


def test_console_and_api_skip_outside_boxes_and_clip_edges():
    item = VisionItem(image=main.demo_image(), detections=(
        Detection((-4, -4, 60, 72), "edge", .75),
        Detection((0, 0, float("nan"), 23), "invalid", .9),
    ))
    assert "invalid" not in main._result_text(item)
    result = main._inference_response(item, 1)
    assert result["count"] == 1
    assert result["detections"][0]["box"] == [0, 0, 60, 72]
