"""流水线性能分析器：纳秒级逐阶段计时 + HTML/文本报告。

用法:
    from vision_core.profiler import ProfiledPipeline
    pipe = ProfiledPipeline(pipeline)
    result = pipe.run(item)
    print(pipe.report_text())
    pipe.report_html("profile.html")
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from html import escape
from pathlib import Path
from typing import Sequence

from .pipeline import Pipeline
from .stage import Stage
from .types import VisionItem


@dataclass
class StageTiming:
    """单个 stage 的耗时记录。"""
    name: str
    elapsed_ns: int
    success: bool
    error: str = ""


@dataclass
class ProfileResult:
    """一次 run() 调用的完整分析结果。"""
    total_ns: int
    stage_timings: list[StageTiming] = field(default_factory=list)
    item_in: VisionItem | None = None
    item_out: VisionItem | None = None

    @property
    def total_ms(self) -> float:
        return self.total_ns / 1_000_000

    @property
    def stage_count(self) -> int:
        return len(self.stage_timings)

    def stage_ms(self, index: int) -> float:
        return self.stage_timings[index].elapsed_ns / 1_000_000


class ProfiledPipeline:
    """Pipeline 的性能分析包装器。

    与原始 Pipeline 接口兼容，但每次 run() 记录逐阶段耗时。
    """

    def __init__(self, pipeline: Pipeline, stage_names: Sequence[str] | None = None):
        self._pipeline = pipeline
        self._stage_names = stage_names
        self._last_profile: ProfileResult | None = None

    @property
    def stages(self) -> tuple[Stage, ...]:
        return self._pipeline.stages

    @property
    def last_profile(self) -> ProfileResult | None:
        return self._last_profile

    def run(self, item: VisionItem) -> VisionItem:
        """执行流水线并记录逐阶段耗时。"""
        timings: list[StageTiming] = []
        current = item
        total_start = time.perf_counter_ns()

        for i, stage in enumerate(self._pipeline.stages):
            start = time.perf_counter_ns()
            name = self._stage_names[i] if self._stage_names and i < len(self._stage_names) else f"stage_{i}"
            try:
                current = stage(current)
                elapsed = time.perf_counter_ns() - start
                timings.append(StageTiming(
                    name=name,
                    elapsed_ns=elapsed,
                    success=True,
                ))
            except Exception as e:
                elapsed = time.perf_counter_ns() - start
                timings.append(StageTiming(
                    name=name,
                    elapsed_ns=elapsed,
                    success=False,
                    error=str(e),
                ))
                self._last_profile = ProfileResult(
                    total_ns=time.perf_counter_ns() - total_start,
                    stage_timings=timings,
                    item_in=item,
                )
                raise

        total_elapsed = time.perf_counter_ns() - total_start
        self._last_profile = ProfileResult(
            total_ns=total_elapsed,
            stage_timings=timings,
            item_in=item,
            item_out=current,
        )
        return current

    # ── 报告生成 ──

    def report_text(self) -> str:
        """生成文本格式的性能报告。"""
        if not self._last_profile:
            return "(无性能数据)"

        p = self._last_profile
        lines = [
            "=" * 56,
            "  Pipeline Profiler Report",
            "=" * 56,
            f"  Total stages : {p.stage_count}",
            f"  Total time   : {p.total_ms:.2f} ms  ({p.total_ns:,} ns)",
            "-" * 56,
            "  #  Stage                   Time (ms)    %   ",
            "-" * 56,
        ]
        for i, st in enumerate(p.stage_timings):
            pct = (st.elapsed_ns / p.total_ns * 100) if p.total_ns > 0 else 0
            marker = " OK" if st.success else f" FAIL  {st.error}"
            lines.append(
                f"  {i:<2} {st.name:<22} {st.elapsed_ns/1_000_000:>9.2f}  {pct:>5.1f}{marker}"
            )
        lines.append("-" * 56)
        return "\n".join(lines)

    def report_html(self, path: str | Path) -> Path:
        """生成 HTML 格式的性能报告（可浏览器打开）。"""
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        if not self._last_profile:
            path.write_text("<html><body><p>无性能数据</p></body></html>", encoding="utf-8")
            return path

        p = self._last_profile
        max_ms = max((st.elapsed_ns for st in p.stage_timings), default=1) / 1_000_000

        bars_html = ""
        colors = ["#4CAF50", "#2196F3", "#FF9800", "#9C27B0", "#009688",
                   "#E91E63", "#00BCD4", "#FF5722", "#607D8B", "#795548"]
        for i, st in enumerate(p.stage_timings):
            pct = (st.elapsed_ns / p.total_ns * 100) if p.total_ns > 0 else 0
            bar_w = (st.elapsed_ns / 1_000_000 / max_ms * 100) if max_ms > 0 else 0
            color = colors[i % len(colors)]
            status = "OK" if st.success else f"FAIL · {escape(st.error)}"
            bars_html += f"""
            <tr>
                <td>{i}</td>
                <td>{escape(st.name)}</td>
                <td>
                    <div style="background:#f0f0f0;border-radius:4px;overflow:hidden">
                        <div style="width:{bar_w:.1f}%;height:20px;background:{color};
                                    border-radius:4px;transition:width .3s"></div>
                    </div>
                </td>
                <td style="text-align:right">{st.elapsed_ns/1_000_000:.2f} ms</td>
                <td style="text-align:right">{pct:.1f}%</td>
                <td style="text-align:center">{status}</td>
            </tr>"""

        html = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head><meta charset="utf-8">
<title>Pipeline Profiler</title>
<style>
  body {{ font-family: -apple-system, 'Segoe UI', sans-serif; margin: 30px; background: #fafafa; }}
  h1 {{ color: #333; }}
  table {{ border-collapse: collapse; width: 100%; max-width: 900px; background: #fff;
            box-shadow: 0 1px 3px rgba(0,0,0,.1); border-radius: 8px; overflow: hidden; }}
  th {{ background: #333; color: #fff; padding: 12px 16px; text-align: left; }}
  td {{ padding: 8px 16px; border-bottom: 1px solid #eee; }}
  .summary {{ margin: 16px 0; padding: 16px; background: #e3f2fd; border-radius: 8px; max-width: 900px; }}
  .summary span {{ margin-right: 24px; }}
</style></head>
<body>
<h1>🔍 Pipeline Profiler</h1>
<div class="summary">
    <span><strong>Stage 数:</strong> {p.stage_count}</span>
    <span><strong>总耗时:</strong> {p.total_ms:.2f} ms</span>
</div>
<table>
<tr><th>#</th><th>Stage</th><th>耗时分布</th><th>耗时</th><th>占比</th><th>状态</th></tr>
{bars_html}
</table>
<p style="color:#999;margin-top:12px">Generated by gyo Vision Pipeline Profiler</p>
</body></html>"""

        path.write_text(html, encoding="utf-8")
        return path


@dataclass
class _StageTotals:
    name: str
    calls: int = 0
    failures: int = 0
    total_ns: int = 0
    peak_ns: int = 0


class BatchProfile:
    """按节点位置汇总，重复出现的同名节点分别统计。"""

    def __init__(self):
        self.stages: list[_StageTotals] = []
        self.errors: list[str] = []
        self.total = self.failed = 0

    def add(self, source: Path, timings: Sequence[StageTiming], error: str | None):
        self.total += 1
        if error is not None:
            self.failed += 1
            if len(self.errors) < 20:
                self.errors.append(f"{source} · {error}")
        self.add_timings(timings)

    def add_timings(self, timings: Sequence[StageTiming]):
        """重试的节点调用另计，图片总数只统计最终结果。"""
        for i, timing in enumerate(timings):
            if i == len(self.stages):
                self.stages.append(_StageTotals(timing.name))
            stage = self.stages[i]
            stage.calls += 1
            stage.failures += int(not timing.success)
            stage.total_ns += timing.elapsed_ns
            stage.peak_ns = max(stage.peak_ns, timing.elapsed_ns)

    def report_html(self, path: Path, seconds: float, workers: int):
        total_ns = sum(s.total_ns for s in self.stages)
        success = self.total - self.failed
        rate = success / seconds if seconds > 0 else 0
        rows = []
        for i, stage in enumerate(self.stages, 1):
            pct = 100 * stage.total_ns / total_ns if total_ns else 0
            rows.append(f"""<tr><td>{i}. {escape(stage.name)}</td>
              <td>{stage.calls}</td><td>{stage.failures}</td>
              <td>{stage.total_ns / stage.calls / 1e6:.2f}</td>
              <td>{stage.peak_ns / 1e6:.2f}</td>
              <td><meter max="100" value="{pct:.3f}"></meter> {pct:.1f}%</td></tr>""")
        errors = ""
        if self.errors:
            items = "".join(f"<li>{escape(e)}</li>" for e in self.errors)
            errors = f"<h2>失败记录（显示前 20 条）</h2><ul>{items}</ul>"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f"""<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<title>批处理性能报告</title><style>
body{{max-width:960px;margin:4em auto;padding:0 24px;font:16px/1.7 system-ui;color:#19334b}}
table{{width:100%;border-collapse:collapse;font-variant-numeric:tabular-nums}}
th,td{{padding:10px;text-align:right;border-bottom:1px solid #dde5ea}}
th{{background:#eef4f7}}th:first-child,td:first-child{{text-align:left}}
meter{{width:55%}}li{{overflow-wrap:anywhere;color:#99351d}}
</style><h1>批处理性能报告</h1>
<p>成功 {success}/{self.total} 张 · {workers} 个工作线程 · 用时 {seconds:.3f} 秒 · {rate:.2f} 张/秒</p>
<table><thead><tr><th>节点</th><th>调用</th><th>失败</th><th>平均 ms</th>
<th>最长 ms</th><th>耗时占比</th></tr></thead><tbody>{''.join(rows)}</tbody></table>
<p>占比按各线程累计的节点耗时计算，包含失败调用。并行运行时累计耗时可能超过实际用时。</p>
{errors}</html>""", encoding="utf-8")
