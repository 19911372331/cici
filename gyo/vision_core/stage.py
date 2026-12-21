"""Stage 协议与注册表：算法节点的统一抽象。

Stage 本质是纯函数 VisionItem -> VisionItem；
工厂函数用闭包携带配置（模型路径、阈值等），返回 Stage。
新增算法 = 写一个工厂函数 + @register("名字")，即可在配置中引用。
"""
from __future__ import annotations

import threading
from inspect import signature
from typing import Callable

from .types import VisionItem

Stage = Callable[[VisionItem], VisionItem]
StageFactory = Callable[..., Stage]

_REGISTRY: dict[str, StageFactory] = {}
_CHECK_FACTORIES: set[str] = set()
_LOCK = threading.Lock()


def register(name: str, *, check_factory: bool = False) -> Callable[[StageFactory], StageFactory]:
    """仅无副作用且不加载模型的工厂可选择在 --check 时执行。"""
    def deco(factory: StageFactory) -> StageFactory:
        with _LOCK:
            if name in _REGISTRY:
                raise KeyError(f"stage '{name}' 已被注册")
            _REGISTRY[name] = factory
            if check_factory:
                _CHECK_FACTORIES.add(name)
        return factory
    return deco


def stage_factory(name: str) -> StageFactory:
    if name not in _REGISTRY:
        raise KeyError(f"未注册的 stage: {name!r}，可用: {sorted(_REGISTRY)}")
    return _REGISTRY[name]


def validate_params(name: str, params: dict) -> None:
    factory = stage_factory(name)
    if name in _CHECK_FACTORIES:
        factory(**params)
    else:
        signature(factory).bind(**params)


def build(name: str, **params) -> Stage:
    return stage_factory(name)(**params)


def available() -> list[str]:
    return sorted(_REGISTRY)
