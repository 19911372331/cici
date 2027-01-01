import json
from pathlib import Path

import pytest

import main
from vision_core import Pipeline
from vision_core.batch import run_batch
from vision_stages.io import write_image
from .test_cli import DEFAULT, run_cli


def records(root):
    return [json.loads(line) for line in (root / "manifest.jsonl").read_text("utf-8").splitlines()]


def test_nested_and_repeated(tmp_path, monkeypatch):
    output = tmp_path / "a/results"
    for directory in ("a", "b"):
        write_image(tmp_path / directory / "样本.png", main.demo_image())
    args = ("--config", DEFAULT.parent / "recipes/prelabel.yaml", "--batch", tmp_path,
            "--output", output, "--workers", 2, "--recursive", "--manifest")
    for _ in range(2):
        run_cli(monkeypatch, *args)
        rows = records(output)
        assert [r["source"] for r in rows] == ["a/样本.png", "b/样本.png"]
        for directory, row in zip(("a", "b"), rows):
            assert row["ok"] and row["attempts"] == 1 and row["count"] == 3
            assert Path(row["artifacts"]["labels"]) == output / directory / "labels/png/样本.txt"
            assert Path(row["artifacts"]["visualization"]).exists()


def test_failed_retries_count_once(tmp_path, monkeypatch):
    (tmp_path / "bad.png").write_bytes(b"invalid")
    write_image(tmp_path / "ok.png", main.demo_image())
    with pytest.raises(SystemExit) as exc:
        run_cli(monkeypatch, "--batch", tmp_path, "--config", DEFAULT, "--retries", 2,
                "--profile", "--manifest", "--workers", 2)
    assert exc.value.code == 1
    failed, ok = records(tmp_path / "output")
    assert not failed["ok"] and failed["attempts"] == 3 and failed["error"]
    assert ok["ok"] and ok["attempts"] == 1
    report = (tmp_path / "output/profile.html").read_text("utf-8")
    assert "成功 1/2" in report and "<td>4</td><td>3</td>" in report


def test_transient_failure(tmp_path):
    calls = []

    def once(item):
        calls.append(item)
        if len(calls) == 1:
            raise OSError("busy")
        return item

    result, = run_batch(Pipeline((once,)), [tmp_path / "a.jpg"], tmp_path / "out",
                        retries=2, profile=True)
    assert result.error is None and result.attempts == 2
    assert not result.previous_timings[0][0].success and result.timings[0].success
    assert calls[0] is not calls[1]


@pytest.mark.parametrize("args", [("--manifest",), ("--recursive",), ("--retries", 1),
                                  ("--batch", ".", "--retries", -1),
                                  ("--batch", ".", "--retries", 6)])
def test_invalid_args(monkeypatch, args):
    with pytest.raises(SystemExit) as exc:
        run_cli(monkeypatch, *args)
    assert exc.value.code == 2


def test_interrupted_manifest_preserves_previous(tmp_path):
    from vision_core.batch import batch_manifest

    target = tmp_path / "manifest.jsonl"
    target.write_text("previous")
    with pytest.raises(OSError):
        with batch_manifest(target) as stream:
            stream.write("partial")
            raise OSError("interrupted")
    assert target.read_text() == "previous"
    assert list(tmp_path.iterdir()) == [target]


def test_recursive_rejects_ancestor_output(tmp_path, monkeypatch):
    src = tmp_path / "images"
    write_image(src / "img.png", main.demo_image())
    with pytest.raises(SystemExit) as exc:
        run_cli(monkeypatch, "--config", DEFAULT, "--batch", src, "--recursive", "--output", tmp_path)
    assert exc.value.code == 1
