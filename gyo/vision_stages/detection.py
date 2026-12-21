"""深度学习检测节点：YOLO（ultralytics），可选依赖，lazy import。

启用: pip install ultralytics，配置中把检测节点换成:
    - yolo_detect: { model: yolov8n.pt, conf: 0.25 }
"""
from __future__ import annotations

import cv2

from vision_core.stage import register, Stage
from vision_core.types import Detection, VisionItem


@register("yolo_detect")
def yolo_detect(model: str = "yolov8n.pt", conf: float = 0.25,
                device: str | None = None) -> Stage:
    if not 0 <= conf <= 1:
        raise ValueError("yolo_detect: conf 必须在 0 到 1 之间")
    try:
        from ultralytics import YOLO
    except ImportError as e:
        raise ImportError("yolo_detect 需要 ultralytics：pip install ultralytics") from e
    net = YOLO(model)

    def _run(item: VisionItem) -> VisionItem:
        if item.image is None:
            raise ValueError("yolo_detect: 无图像")
        image = item.image
        if image.ndim == 2:
            image = cv2.cvtColor(image, cv2.COLOR_GRAY2BGR)
        results = net.predict(image, conf=conf, device=device, verbose=False)
        if not results or results[0].boxes is None or not len(results[0].boxes):
            return item
        result = results[0]
        # 整帧结果一次转到 CPU，避免按框读取 GPU 标量触发反复同步。
        boxes = result.boxes.cpu()
        dets = tuple(
            Detection(box=tuple(map(float, xyxy)), label=result.names[int(cls)], score=float(score))
            for xyxy, cls, score in zip(boxes.xyxy.tolist(), boxes.cls.tolist(),
                                        boxes.conf.tolist(), strict=True)
        )
        return item.with_(detections=item.detections + dets)
    return _run
