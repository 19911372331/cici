"""深度学习检测节点：YOLO（ultralytics），可选依赖，lazy import。

启用: pip install ultralytics，配置中把检测节点换成:
    - yolo_detect: { model: yolov8n.pt, conf: 0.25 }
"""
from __future__ import annotations

from vision_core.stage import register, Stage
from vision_core.types import Detection, VisionItem


@register("yolo_detect")
def yolo_detect(model: str = "yolov8n.pt", conf: float = 0.25,
                device: str | None = None) -> Stage:
    try:
        from ultralytics import YOLO
    except ImportError as e:
        raise ImportError("yolo_detect 需要 ultralytics：pip install ultralytics") from e
    net = YOLO(model)

    def _run(item: VisionItem) -> VisionItem:
        if item.image is None:
            raise ValueError("yolo_detect: 无图像")
        results = net.predict(item.image, conf=conf, device=device, verbose=False)
        if not results:
            return item.with_(detections=item.detections)
        result = results[0]
        boxes = result.boxes
        if boxes is None:
            return item.with_(detections=item.detections)
        dets = tuple(
            Detection(box=tuple(map(float, b.xyxy[0].tolist())),
                      label=result.names[int(b.cls[0])],
                      score=float(b.conf[0]))
            for b in boxes
        )
        return item.with_(detections=item.detections + dets)
    return _run