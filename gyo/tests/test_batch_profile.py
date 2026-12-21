"""批处理并行一致性和性能分析回归测试。"""
from pathlib import Path

import pytest

import main
from vision_core import Pipeline, VisionItem
from vision_core.profiler import ProfiledPipeline
from vision_stages.io import write_image
from .test_cli import DEFAULT, run_cli


def test_parallel_matches_serial_and_preserves_order(tmp_path, monkeypatch, capsys):
    src = tmp_path / "images"
    for i in range(9):
        write_image(src / f"{i}.jpg", main.demo_image()[:, i * 7:])
    serial = tmp_path / "serial"
    parallel = tmp_path / "parallel"
    for directory, workers in [(serial, 1), (parallel, 3)]:
        run_cli(monkeypatch, "--config", DEFAULT, "--batch", src, "--output", directory,
                "--workers", workers)
        log = capsys.readouterr().out
        positions = [log.index(f"{i}.jpg") for i in range(9)]
        assert positions == sorted(positions)
        assert len(list(directory.iterdir())) == 18
    for path in serial.iterdir():
        assert (parallel / path.name).read_bytes() == path.read_bytes()


def test_batch_profile_with_broken_image(tmp_path, monkeypatch):
    write_image(tmp_path / "a.jpg", main.demo_image())
    (tmp_path / "b&c.jpg").write_bytes(b"invalid")
    with pytest.raises(SystemExit) as exc:
        run_cli(monkeypatch, "--config", DEFAULT, "--batch", tmp_path, "--workers", 2, "--profile")
    assert exc.value.code == 1
    report = (tmp_path / "output/profile.html").read_text(encoding="utf-8")
    assert "成功 1/2" in report
    assert "b&amp;c.jpg" in report
    assert "load</td>" in report and "<td>2</td><td>1</td>" in report
    assert "contour_propose" in report


def test_single_profile_uses_stage_names(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    write_image(tmp_path / "image.png", main.demo_image())
    run_cli(monkeypatch, "--config", DEFAULT, "--image", "image.png", "--profile")
    report = Path("outputs/profile.html").read_text(encoding="utf-8")
    assert "contour_propose" in report and "stage_0" not in report


def test_batch_profile_write_failure(tmp_path, monkeypatch, capsys):
    write_image(tmp_path / "a.jpg", main.demo_image())
    (tmp_path / "output/profile.html").mkdir(parents=True)
    with pytest.raises(SystemExit) as exc:
        run_cli(monkeypatch, "--config", DEFAULT, "--batch", tmp_path, "--profile")
    assert exc.value.code == 1
    assert "无法写入性能报告" in capsys.readouterr().err


def test_failed_profile_replaces_previous_result(tmp_path):
    def check(item):
        if item.image is None:
            raise ValueError("bad <input>")
        return item

    profiler = ProfiledPipeline(Pipeline((check,)), ["check"])
    profiler.run(VisionItem(image=main.demo_image()))
    with pytest.raises(ValueError):
        profiler.run(VisionItem())
    assert profiler.last_profile.item_out is None
    assert not profiler.last_profile.stage_timings[0].success
    html = profiler.report_html(tmp_path / "nested/report.html").read_text(encoding="utf-8")
    assert "bad &lt;input&gt;" in html and "FAIL" in html


def test_worker_selection(monkeypatch):
    monkeypatch.setattr(main.os, "cpu_count", lambda: 12)
    assert main._batch_workers(["load", "resize", "report"], None) == 4
    assert main._batch_workers(["load", "yolo_detect"], 4) == 1
    assert main._batch_workers(["custom_stage"], None) == 1
    assert main._batch_workers(["load"], 1) == 1


@pytest.mark.parametrize("args", [("--workers", 2), ("--batch", ".", "--workers", 0)])
def test_invalid_worker_arguments(monkeypatch, args):
    with pytest.raises(SystemExit) as exc:
        run_cli(monkeypatch, *args)
    assert exc.value.code == 2
