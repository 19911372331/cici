"""Stage 注册表与 Pipeline 编排测试。"""
from __future__ import annotations

import pytest

from vision_core.pipeline import Pipeline, from_config
from vision_core.stage import Stage, available, build, register
from vision_core.types import VisionItem


class TestRegistry:
    def _make_dummy(self, label: str = "dummy") -> Stage:
        def _run(item: VisionItem) -> VisionItem:
            return item.with_(meta={**item.meta, label: True})
        return _run

    def test_register_and_build(self):
        @register("test_echo")
        def _():
            def _run(item: VisionItem) -> VisionItem:
                return item
            return _run
        stg = build("test_echo")
        assert stg is not None
        result = stg(VisionItem())
        assert result is not None

    def test_available(self):
        names = available()
        assert "load" in names
        assert "resize" in names
        assert isinstance(names, list)

    def test_build_unknown(self):
        with pytest.raises(KeyError, match="未注册"):
            build("nonexistent_stage_42")

    def test_register_duplicate(self):
        """重复注册同名 stage 应抛出异常。"""
        @register("test_dup")
        def _first():
            def _run(item: VisionItem) -> VisionItem:
                return item
            return _run

        with pytest.raises(KeyError, match="已被注册"):

            @register("test_dup")  # type: ignore[no-redef]
            def _second():
                def _run(item: VisionItem) -> VisionItem:
                    return item
                return _run

    def test_multiple_stages_chain(self):
        results: list[str] = []

        @register("test_trace_a")
        def _():
            def _run(item: VisionItem) -> VisionItem:
                results.append("a")
                return item
            return _run

        @register("test_trace_b")
        def _():
            def _run(item: VisionItem) -> VisionItem:
                results.append("b")
                return item
            return _run

        pipe = Pipeline(stages=(build("test_trace_a"), build("test_trace_b")))
        pipe.run(VisionItem())
        assert results == ["a", "b"]


class TestPipeline:
    def test_empty_stages_runs(self):
        pipe = Pipeline(stages=())
        result = pipe.run(VisionItem(meta={"x": 1}))
        assert result.meta["x"] == 1

    def test_from_config_valid(self):
        cfg = {"pipeline": [{"load": {}}]}
        pipe = from_config(cfg)
        assert len(pipe.stages) == 1

    def test_from_config_missing_key(self):
        with pytest.raises(ValueError, match="缺少"):
            from_config({})

    def test_from_config_wrong_type(self):
        with pytest.raises(TypeError, match="列表"):
            from_config({"pipeline": {"load": {}}})

    def test_from_config_empty_list(self):
        with pytest.raises(ValueError, match="为空"):
            from_config({"pipeline": []})

    def test_from_config_bad_step(self):
        with pytest.raises((TypeError, ValueError)):
            from_config({"pipeline": ["not_a_dict"]})

    def test_reduce_correctness(self):
        def add_tag(tag: str) -> Stage:
            def _run(item: VisionItem) -> VisionItem:
                return item.with_(meta={**item.meta, tag: True})
            return _run

        pipe = Pipeline(stages=(add_tag("a"), add_tag("b")))
        result = pipe.run(VisionItem())
        assert result.meta.get("a") is True
        assert result.meta.get("b") is True
