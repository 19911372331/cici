"""使用本机随机端口验证 HTTP 推理接口。"""
import json
import threading
from http.client import HTTPConnection
from pathlib import Path

import numpy as np
import pytest

import main
from vision_stages.io import write_image


@pytest.fixture
def server(tmp_path, monkeypatch):
    root = tmp_path / "images"
    img = np.zeros((101, 200, 3), dtype=np.uint8)
    write_image(root / "样本.png", img)
    write_image(tmp_path / "other.png", img)
    monkeypatch.setenv("GYO_API_TOKEN", "test-token")
    cfg = {"pipeline": [{"load": {}}, {"resize": {"max_side": 100}},
                        {"contour_propose": {}}, {"resize": {"max_side": 80}},
                        {"visualize": {"out": tmp_path / "vis.jpg"}},
                        {"report": {"out": tmp_path / "report.jpg"}},
                        {"crop_detections": {"out_dir": tmp_path / "crops"}},
                        {"yolo_labels": {"out_dir": tmp_path / "labels"}}]}
    with main._create_server(cfg, "127.0.0.1", 0, str(root)) as httpd:
        thread = threading.Thread(target=httpd.serve_forever, args=(0.02,), daemon=True)
        thread.start()
        try:
            yield httpd.server_address
        finally:
            httpd.shutdown()
            thread.join(timeout=2)


def post(server, data, token="test-token", content_type="application/json"):
    connection = HTTPConnection(*server, timeout=3)
    body = data if isinstance(data, bytes) else json.dumps(data).encode()
    try:
        connection.request("POST", "/infer", body, {
            "Content-Type": content_type, "Authorization": f"Bearer {token}"})
        response = connection.getresponse()
        return response.status, json.loads(response.read())
    finally:
        connection.close()


def test_infer_original_coordinates(server):
    status, result = post(server, {"image": "样本.png"})
    assert status == 200
    assert result["original_size"] == [200, 101]
    assert result["scale"] == pytest.approx([80 / 200, 40 / 101])
    assert result["detections"][0]["box"] == [0, 0, 200, 101]


def test_repeated_requests_keep_separate_outputs(server, tmp_path):
    first, second = (post(server, {"image": "样本.png"})[1] for _ in range(2))
    assert first["request_id"] != second["request_id"]
    for result in (first, second):
        root = tmp_path / "requests" / result["request_id"]
        outputs = result["artifacts"]
        for path in (outputs["visualization"], outputs["report"], outputs["labels"], *outputs["crops"]):
            assert Path(path).is_relative_to(root) and Path(path).is_file()
    assert not (tmp_path / "vis.jpg").exists()


def test_reject_invalid_requests(server):
    assert post(server, {}, token="wrong")[0] == 401
    assert post(server, {}, content_type="text/plain")[0] == 415
    assert post(server, b"x" * 65537)[0] == 413
    for data in (b"{", [], {"image": 1}, {"image": "../other.png"},
                 {"image": "no.png"}, {"image": "test.txt"}):
        assert post(server, data)[0] == 400
    assert post(server, {"image": "样本.png"})[0] == 200


def test_nonlocal_binding_requires_token(monkeypatch, tmp_path):
    monkeypatch.delenv("GYO_API_TOKEN", raising=False)
    with pytest.raises(ValueError, match="GYO_API_TOKEN"):
        main._create_server({}, "0.0.0.0", 0, str(tmp_path))
