"""CLI 回归测试，所有图片写入 pytest 临时目录。"""
import sys
from pathlib import Path

import cv2
import pytest

import main
from vision_stages.io import _imread_unicode, write_image


DEFAULT = Path(main.__file__).parent / "configs/default.yaml"


def run_cli(monkeypatch, *args):
    monkeypatch.setattr(sys, "argv", ["main.py", *map(str, args)])
    main.main()


def test_batch_separates_all_artifacts(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    src = tmp_path / "输入"
    out = tmp_path / "结果"
    for name in ("测试.jpg", "测试.png"):
        write_image(src / name, main.demo_image())
    config = tmp_path / "batch.yaml"
    config.write_text(DEFAULT.read_text(encoding="utf-8") + """
  - mask: {}
  - crop_detections: {}
""", encoding="utf-8")
    run_cli(monkeypatch, "--config", config, "--batch", src, "--output", out)
    for name in ("测试.jpg", "测试.png"):
        for suffix in ("vis.jpg", "report.jpg", "mask.png"):
            assert _imread_unicode(out / f"{name}_{suffix}") is not None
        assert len(list((out / f"{name}_crops").glob("*.jpg"))) == 3
    assert not Path("outputs").exists()


def test_batch_does_not_count_failed_writes(tmp_path, monkeypatch, capsys):
    write_image(tmp_path / "a.png", main.demo_image())
    write_image(tmp_path / "b.png", main.demo_image())
    # 报告目标被同名目录占用，第一张图保存失败后应继续处理下一张。
    (tmp_path / "output/a.png_report.jpg").mkdir(parents=True)
    with pytest.raises(SystemExit) as exc:
        run_cli(monkeypatch, "--config", DEFAULT, "--batch", tmp_path)
    assert exc.value.code == 1
    assert "完成: 1/2" in capsys.readouterr().out
    assert (tmp_path / "output/b.png_report.jpg").is_file()


def test_debug_recipe_grayscale_and_single_output(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    recipe = DEFAULT.parent / "recipes/debug_profile.yaml"
    run_cli(monkeypatch, "--config", recipe, "--demo", "--output", "图片.png")
    vis = _imread_unicode("图片.png", cv2.IMREAD_UNCHANGED)
    report = _imread_unicode("outputs/report.jpg")
    assert vis.shape == (480, 640, 3)
    assert report.shape == (480, 960, 3)
    assert abs(int(report[120, 100, 0]) - 30) < 5
    assert not Path("outputs/vis.jpg").exists()


@pytest.mark.parametrize("content", [None, "pipeline: [", "pipeline: []",
                                     "pipeline: [{resize: {max_side: -1}}]",
                                     "pipeline: [{mask: {fill_value: 256}}]",
                                     "pipeline: [{crop_detections: {padding: 0.2}}]",
                                     "pipeline: [{contour_propose: {polarity: bad}}]",
                                     "pipeline: [{yolo_labels: {class_ids: {obj: -1}}}]",
                                     "pipeline: [{invalid_stage: {}}]",
                                     "pipeline: [{visualize: {}}]",
                                     "pipeline: [{resize: {typo: 1}}]"])
def test_check_failure_exits_nonzero(tmp_path, monkeypatch, content):
    path = tmp_path / "bad.yaml"
    if content is not None:
        path.write_text(content)
    with pytest.raises(SystemExit) as exc:
        run_cli(monkeypatch, "--config", path, "--check")
    assert exc.value.code == 1


def test_check_recipes_without_loading_models(monkeypatch):
    for config in DEFAULT.parent.rglob("*.yaml"):
        run_cli(monkeypatch, "--check", config)


def test_batch_prelabel_keeps_both_formats_and_manual_edits(tmp_path, monkeypatch):
    recipe = DEFAULT.parent / "recipes/prelabel.yaml"
    for ext in ("jpg", "png"):
        write_image(tmp_path / f"工业件.{ext}", main.demo_image())
    args = ("--config", recipe, "--batch", tmp_path)
    run_cli(monkeypatch, *args)
    run_cli(monkeypatch, *args)
    for ext in ("jpg", "png"):
        path = tmp_path / "output/labels" / ext / "工业件.txt"
        assert len(path.read_text().splitlines()) == 3
    path.write_text("manual")
    with pytest.raises(SystemExit) as exc:
        run_cli(monkeypatch, *args)
    assert exc.value.code == 1
    assert path.read_text() == "manual"


def test_prelabel_warns_if_existing_file_becomes_stale(tmp_path, monkeypatch, capsys):
    recipe = DEFAULT.parent / "recipes/prelabel.yaml"
    img = main.demo_image()
    img.fill(0)
    write_image(tmp_path / "empty.png", img)
    path = tmp_path / "output/labels/png/empty.txt"
    path.parent.mkdir(parents=True)
    path.write_text("manual")
    with pytest.raises(SystemExit):
        run_cli(monkeypatch, "--config", recipe, "--batch", tmp_path)
    assert "需复核" in capsys.readouterr().out
    assert path.read_text() == "manual"


def test_bad_diagram_and_missing_image(tmp_path, monkeypatch):
    path = tmp_path / "bad.yaml"
    path.write_text("pipeline: [{}]", encoding="utf-8")
    with pytest.raises(SystemExit, match="pipeline"):
        run_cli(monkeypatch, "--config", path, "--diagram")
    with pytest.raises(SystemExit, match="图片处理失败"):
        run_cli(monkeypatch, "--config", DEFAULT, "--image", tmp_path / "missing.jpg")
