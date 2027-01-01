"""有界批处理，工作线程只返回统计信息，不在队列中保留图片。"""
from __future__ import annotations

import json
import os
import time
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import dataclass, field
from itertools import islice
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Iterator, Sequence

from .pipeline import Pipeline
from .profiler import ProfiledPipeline, StageTiming
from .types import VisionItem


@dataclass
class BatchResult:
    source: Path
    elapsed_ms: float
    count: int
    error: str | None
    timings: list[StageTiming]
    previous_timings: list[list[StageTiming]] = field(default_factory=list)
    artifacts: dict = field(default_factory=dict)

    @property
    def attempts(self) -> int:
        return 1 + len(self.previous_timings)


def image_files(root: Path, output: Path, extensions: set[str], recursive: bool) -> list[Path]:
    """跳过本次输出树和目录链接，避免下一次把生成图当成输入。"""
    destination = output.resolve()
    source = root.resolve()
    if source == destination:
        raise ValueError("输出目录不能与输入目录相同，以免覆盖原图")
    if recursive and source.is_relative_to(destination):
        raise ValueError("递归处理时输出目录不能包含输入目录")
    if not recursive:
        return sorted(p for p in root.iterdir() if p.suffix.lower() in extensions and p.is_file())

    def fail(exc):
        raise exc

    images = []
    for folder, dirs, names in os.walk(root, onerror=fail):
        base = Path(folder)
        dirs[:] = [d for d in dirs if not (base / d).is_symlink()
                   and (base / d).resolve() != destination]
        for name in names:
            path = base / name
            if path.suffix.lower() in extensions and not path.is_symlink() and path.is_file():
                images.append(path)
    return sorted(images)


@contextmanager
def batch_manifest(destination: Path | None):
    """按顺序流式记录，整批结束后原子替换上次清单。"""
    if destination is None:
        yield None
        return
    stream = NamedTemporaryFile("w", encoding="utf-8", dir=destination.parent, delete=False)
    temp = Path(stream.name)
    try:
        with stream:
            yield stream
        temp.replace(destination)
    finally:
        temp.unlink(missing_ok=True)


def write_record(stream, source: Path, result: BatchResult) -> None:
    record = {"source": source.as_posix(), "ok": result.error is None,
              "attempts": result.attempts, "elapsed_ms": round(result.elapsed_ms, 3),
              "count": result.count, "error": result.error, "artifacts": result.artifacts}
    stream.write(json.dumps(record, ensure_ascii=False, default=str) + "\n")


def run_batch(pipe: Pipeline, images: Sequence[Path], out_dir: Path, workers: int = 1,
              profile: bool = False, stage_names: Sequence[str] = (), *,
              root: Path | None = None, retries: int = 0) -> Iterator[BatchResult]:
    """按输入顺序返回结果。并行时调用方需确保各节点可重入。"""
    if workers < 1:
        raise ValueError("workers 必须大于 0")

    if type(retries) is not int or not 0 <= retries <= 5:
        raise ValueError("retries 必须为 0 到 5 之间的整数")

    def process(path: Path) -> BatchResult:
        prefix = out_dir / (path.relative_to(root) if root is not None else path.name)
        profiler = ProfiledPipeline(pipe, stage_names) if profile else None
        start = time.perf_counter()
        previous = []
        for attempt in range(retries + 1):
            item = VisionItem(meta={"source": str(path), "batch_prefix": prefix})
            try:
                result = (profiler or pipe).run(item)
                count = len(result.visible_detections())
                artifacts = result.artifacts
                error = None
            except Exception as exc:
                count, artifacts = 0, {}
                error = f"{type(exc).__name__}: {exc}"
            record = profiler.last_profile if profiler else None
            timings = record.stage_timings if record else []
            if error is None or attempt == retries:
                break
            previous.append(timings)
        elapsed = (time.perf_counter() - start) * 1000
        return BatchResult(path, elapsed, count, error, timings, previous, artifacts)

    if workers == 1:
        yield from map(process, images)
        return

    # Python 3.10–3.13 的 Executor.map 会一次性提交整个目录。
    with ThreadPoolExecutor(max_workers=workers) as pool:
        remaining = iter(images)
        pending = deque(pool.submit(process, p) for p in islice(remaining, 2 * workers))
        while pending:
            result = pending.popleft().result()
            path = next(remaining, None)
            if path is not None:
                pending.append(pool.submit(process, path))
            yield result
