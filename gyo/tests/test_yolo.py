"""用模拟模型验证 YOLO 适配层，无需训练权重和 GPU。"""
import sys
from types import SimpleNamespace

import numpy as np
import pytest

from vision_core import Detection, VisionItem
from vision_stages.detection import yolo_detect


class Boxes:
    def __init__(self, n):
        self.n = n
        self.transfers = 0

    def __len__(self):
        return self.n

    def cpu(self):
        self.transfers += 1
        return SimpleNamespace(
            xyxy=np.tile([1., 2., 8., 9.], (self.n, 1)),
            cls=np.arange(self.n) % 2,
            conf=np.full(self.n, .87),
        )


def test_one_transfer_per_frame_and_gray_input(monkeypatch):
    boxes = Boxes(128)
    predictions = []

    def predict(image, **kwargs):
        predictions.append(image.shape)
        return [SimpleNamespace(boxes=boxes, names={0: "a", 1: "b"})]

    net = SimpleNamespace(predict=predict)
    monkeypatch.setitem(sys.modules, "ultralytics", SimpleNamespace(YOLO=lambda model: net))
    stage = yolo_detect()
    item = VisionItem(image=np.zeros((10, 12), np.uint8),
                      detections=(Detection((0, 0, 1, 1), "existing", .4),))
    result = stage(item)
    assert predictions == [(10, 12, 3)]
    assert boxes.transfers == 1
    assert result.image is item.image
    assert result.detections[0] == item.detections[0]
    assert len(result.detections) == 129
    assert result.detections[1] == Detection((1, 2, 8, 9), "a", .87)
    assert result.detections[2].label == "b"


@pytest.mark.parametrize("results", [[], [SimpleNamespace(boxes=None)], [SimpleNamespace(boxes=Boxes(0))]])
def test_empty_predictions(monkeypatch, results):
    net = SimpleNamespace(predict=lambda image, **kwargs: results)
    monkeypatch.setitem(sys.modules, "ultralytics", SimpleNamespace(YOLO=lambda model: net))
    item = VisionItem(image=np.zeros((10, 12, 3), np.uint8))
    assert yolo_detect()(item) is item


def test_invalid_threshold_before_import():
    with pytest.raises(ValueError, match="conf"):
        yolo_detect(conf=1.5)
