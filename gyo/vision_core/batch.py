"""有界批处理，工作线程只返回统计信息，不在队列中保留图片。"""
from __future__ import annotations

import time
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from itertools import islice
from pathlib import Path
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


def run_batch(pipe: Pipeline, images: Sequence[Path], out_dir: Path, workers: int = 1,
              profile: bool = False, stage_names: Sequence[str] = ()) -> Iterator[BatchResult]:
    """按输入顺序返回结果。并行时调用方需确保各节点可重入。"""
    if workers < 1:
        raise ValueError("workers 必须大于 0")

    def process(path: Path) -> BatchResult:
        item = VisionItem(meta={"source": str(path), "batch_prefix": out_dir / path.name})
        profiler = ProfiledPipeline(pipe, stage_names) if profile else None
        start = time.perf_counter()
        try:
            count = len((profiler or pipe).run(item).visible_detections())
            error = None
        except Exception as exc:
            count = 0
            error = f"{type(exc).__name__}: {exc}"
        elapsed = (time.perf_counter() - start) * 1000
        record = profiler.last_profile if profiler else None
        return BatchResult(path, elapsed, count, error, record.stage_timings if record else [])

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
