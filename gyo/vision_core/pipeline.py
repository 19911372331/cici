"""流水线编排：线性 compose + 配置驱动构建。"""
from __future__ import annotations

from dataclasses import dataclass
from functools import reduce

from .stage import Stage, build
from .types import VisionItem


@dataclass(frozen=True)
class Pipeline:
    stages: tuple[Stage, ...]

    def run(self, item: VisionItem) -> VisionItem:
        return reduce(lambda it, stage: stage(it), self.stages, item)


def parse_steps(cfg: dict) -> list[tuple[str, dict]]:
    if not isinstance(cfg, dict):
        raise TypeError("配置必须是映射")
    steps = cfg.get("pipeline")
    if steps is None:
        raise ValueError(
            "配置缺少 'pipeline' 列表。正确格式示例:\n"
            "  pipeline:\n"
            "    - load: {}\n"
            "    - resize: { max_side: 1280 }"
        )
    if not isinstance(steps, list):
        raise TypeError(
            f"'pipeline' 必须是列表，收到 {type(steps).__name__}。\n"
            "正确格式: pipeline 下每个元素前带 '- ':\n"
            "  pipeline:\n"
            f"    - stage_name: {{}}"
        )
    if not steps:
        raise ValueError("pipeline 列表为空，至少需要 1 个 stage")
    stages = []
    for i, step in enumerate(steps):
        if not isinstance(step, dict):
            raise TypeError(f"pipeline[{i}] 必须是映射，收到 {type(step).__name__}: {step!r}")
        if len(step) != 1:
            raise ValueError(
                f"pipeline[{i}] 应包含 1 个 stage 映射，收到 {len(step)} 个: {step!r}\n"
                "正确格式: - stage_name: {param: value}"
            )
        (name, params), = step.items()
        if not isinstance(name, str) or (params is not None and not isinstance(params, dict)):
            raise TypeError(f"pipeline[{i}] 节点名必须是字符串，参数必须是映射")
        stages.append((name, params or {}))
    return stages


def from_steps(steps: list[tuple[str, dict]]) -> Pipeline:
    return Pipeline(tuple(build(name, **params) for name, params in steps))


def from_config(cfg: dict) -> Pipeline:
    """cfg 形如: {"pipeline": [{"load": {}}, {"yolo_detect": {"conf": 0.3}}]}"""
    return from_steps(parse_steps(cfg))
