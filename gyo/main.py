"""入口：配置驱动的视觉流水线 CLI — 行业级版本。

用法:
    python main.py --demo                          # 使用合成图做冒烟验证
    python main.py --image path/to/img.jpg         # 处理单张图片
    python main.py --batch path/to/images/         # 批量处理目录
    python main.py --serve --port 8080             # 启动 HTTP 推理服务
    python main.py --profile --image a.jpg         # 带性能分析处理图片
    python main.py --list-stages                   # 查看可用算法节点
"""
from __future__ import annotations

__version__ = "2.0.0"
__pipeline_name__ = "gyo Vision Pipeline"

import io
import sys

import argparse
import json
import time
from pathlib import Path

import cv2
import numpy as np
import yaml

import vision_stages  # noqa: F401  import 副作用：注册全部内置 stage
from vision_core import VisionItem, available, from_config
from vision_core.profiler import ProfiledPipeline

if sys.stdout and hasattr(sys.stdout, 'encoding') and sys.stdout.encoding:
    enc = sys.stdout.encoding.lower()
    if enc in ('gbk', 'gb2312', 'gb18030'):
        try:
            sys.stdout.reconfigure(encoding='utf-8')
        except (AttributeError, ValueError):
            sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')

_VISUALIZATION_KEY = "visualization"


# ── 工具函数 ──


def demo_image() -> np.ndarray:
    """生成带三个暗色形状的合成图，供零数据冒烟验证。"""
    img = np.full((480, 640, 3), 240, dtype=np.uint8)
    cv2.rectangle(img, (60, 80), (180, 220), (30, 30, 30), -1)
    cv2.rectangle(img, (320, 150), (520, 380), (60, 60, 60), -1)
    cv2.circle(img, (140, 360), 55, (10, 10, 10), -1)
    return img


def _load_config(path: str) -> dict:
    """加载并解析 YAML 配置文件。"""
    try:
        return yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    except FileNotFoundError:
        print(f"! 配置文件不存在: {path}", file=sys.stderr)
        sys.exit(1)
    except yaml.YAMLError as e:
        print(f"! 配置文件格式有误: {e}", file=sys.stderr)
        sys.exit(1)


def _build_pipe(cfg: dict, output: str | None = None) -> tuple:
    """构建流水线，返回 (管道, stage_names)。
    
    如果安装了 rich，使用 rich 表格显示配置概览。
    """
    if output:
        for step in cfg.get("pipeline", []):
            if isinstance(step, dict) and "visualize" in step:
                step["visualize"]["out"] = output
                break
    try:
        pipe = from_config(cfg)
        names = [list(s.keys())[0] for s in cfg.get("pipeline", [])]
        return pipe, names
    except (ValueError, KeyError, TypeError) as e:
        print(f"! 流水线配置无效: {e}", file=sys.stderr)
        sys.exit(1)


def _pipeline_diagram(cfg: dict) -> str:
    """生成流水线 ASCII 流程图。"""
    steps = cfg.get("pipeline", [])
    if not steps:
        return "(空流水线)"
    
    names = []
    for s in steps:
        if isinstance(s, dict):
            name = list(s.keys())[0]
            params = s[name]
            if params:
                param_str = ", ".join(f"{k}={v}" for k, v in params.items())
                names.append(f"{name}({param_str})")
            else:
                names.append(name)
    
    width = max(len(n) for n in names) + 4
    lines = []
    lines.append("  " + "=" * (width + 4))
    lines.append("  | Pipeline Flow Diagram")
    lines.append("  " + "=" * (width + 4))
    
    for i, n in enumerate(names):
        if i == 0:
            lines.append(f"  | {n:<{width}}|  (input)")
        else:
            lines.append(f"  | {n:<{width}}|")
        lines.append(f"  |{'─' * (width)}+--->")
    
    lines.append(f"  |{' ' * (width)}|  (output)")
    lines.append("  " + "=" * (width + 4))
    
    left_gutter = " " * 4
    result = []
    for i, n in enumerate(names):
        arrow = "┌─" if i == 0 else "├─"
        result.append(f"{left_gutter}{arrow} {n}")
    result.append(f"{left_gutter}└─ [output]")
    
    return "\n".join([
        "┌─ Pipeline Flow ─────────────────────┐",
    ] + [f"│  {i+1}. {n}" for i, n in enumerate(names)] + [
        f"└─ {len(names)} stages total ─────────────┘"
    ])


def _describe_stages(cfg: dict | None = None) -> str:
    """显示所有已注册 stage 的详细信息。"""
    names = available()
    lines = [f"已注册 Stage ({len(names)}):", ""]
    
    # 给每个 stage 加一段描述
    descriptions = {
        "load": "从文件路径加载图片",
        "resize": "等比缩放至最长边不超过 max_side",
        "grayscale": "将彩色图转为灰度图",
        "contour_propose": "基于连通域的目标候选框提取（传统 CV）",
        "yolo_detect": "YOLO 深度学习目标检测（需 ultralytics）",
        "visualize": "绘制检测框并保存可视化结果图",
        "report": "生成诊断报告图：统计分析 + 检测结果 + 运行信息",
        "crop_detections": "将每个检测目标裁切为独立图片",
        "mask": "从检测框生成二值掩码图像",
    }
    
    for n in names:
        desc = descriptions.get(n, "")
        params = ""
        if cfg:
            for s in cfg.get("pipeline", []):
                if isinstance(s, dict) and n in s:
                    if s[n]:
                        params = f" 参数: {s[n]}"
        lines.append(f"  [{n}]")
        if desc:
            lines.append(f"       {desc}")
        if params:
            lines.append(f"       {params}")
        lines.append("")
    
    return "\n".join(lines)


def _check_config(path: str) -> str:
    """验证配置文件，返回检查报告。"""
    cfg_path = Path(path)
    if not cfg_path.exists():
        return f"[FAIL] 文件不存在: {path}"
    
    try:
        text = cfg_path.read_text(encoding="utf-8")
    except Exception as e:
        return f"[FAIL] 无法读取: {e}"
    
    try:
        cfg = yaml.safe_load(text)
    except yaml.YAMLError as e:
        return f"[FAIL] YAML 格式错误: {e}"
    
    if not isinstance(cfg, dict):
        return f"[FAIL] 配置必须是 mapping，收到 {type(cfg).__name__}"
    
    pipeline = cfg.get("pipeline")
    if pipeline is None:
        return "[FAIL] 缺少 'pipeline' 键"
    if not isinstance(pipeline, list):
        return f"[FAIL] 'pipeline' 必须是列表，收到 {type(pipeline).__name__}"
    if not pipeline:
        return "[FAIL] pipeline 列表为空"
    
    results = []
    results.append(f"[OK] 文件: {path}")
    results.append(f"[OK] YAML 语法: 正确")
    results.append(f"[OK] Stage 数: {len(pipeline)}")
    
    for i, step in enumerate(pipeline):
        if not isinstance(step, dict):
            results.append(f"[FAIL] pipeline[{i}] 不是 mapping")
            continue
        if len(step) != 1:
            results.append(f"[FAIL] pipeline[{i}] 包含 {len(step)} 个 stage（应为 1 个）")
            continue
        name = list(step.keys())[0]
        if name not in available():
            results.append(f"[WARN] pipeline[{i}] '{name}' 未注册")
        else:
            results.append(f"[OK] pipeline[{i}] '{name}'")
    
    return "\n".join(results)


def _result_text(result: VisionItem, elapsed_ms: float = 0) -> str:
    """生成格式化的检测结果文本。"""
    lines = [f"检测目标数: {len(result.detections)}"]
    if result.detections:
        labels = {}
        for d in result.detections:
            labels[d.label] = labels.get(d.label, 0) + 1
        lines.append(f"类别分布: {', '.join(f'{k}={v}' for k, v in sorted(labels.items()))}")
        lines.append("")
        for d in result.detections:
            box = tuple(round(v) for v in d.box)
            lines.append(f"  [{d.label}] score={d.score:.2f}  box=({box[0]},{box[1]},{box[2]},{box[3]})")
    if elapsed_ms:
        lines.append(f"")
        lines.append(f"耗时: {elapsed_ms:.1f} ms")
    if _VISUALIZATION_KEY in result.artifacts:
        lines.append(f"可视化: {result.artifacts[_VISUALIZATION_KEY]}")
    return "\n".join(lines)


# ── 核心处理函数 ──


def process_one(pipe, item: VisionItem, profile: bool = False) -> VisionItem:
    """处理单个 VisionItem。"""
    if profile:
        profiled = ProfiledPipeline(pipe)
        result = profiled.run(item)
        print(profiled.report_text())
        profiled.report_html("outputs/profile.html")
        print(f"(HTML 报告: outputs/profile.html)")
        return result
    return pipe.run(item)


def process_image(pipe, image_path: str, output: str | None = None,
                  profile: bool = False) -> VisionItem:
    """从文件路径加载并处理单张图片。"""
    item = VisionItem(meta={"source": image_path})
    start = time.perf_counter()
    result = process_one(pipe, item, profile=profile)
    elapsed = (time.perf_counter() - start) * 1000
    print(_result_text(result, elapsed))
    return result


# ── 批处理模式 ──


def batch_mode(pipe, src_dir: str, output_dir: str | None = None) -> None:
    """批量处理目录下的所有图片。"""
    src = Path(src_dir)
    if not src.is_dir():
        print(f"! 目录不存在: {src_dir}", file=sys.stderr)
        sys.exit(1)

    exts = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}
    images = sorted(p for p in src.iterdir() if p.suffix.lower() in exts and p.is_file())
    if not images:
        print(f"! 目录中无图片文件: {src_dir}", file=sys.stderr)
        return

    total = len(images)
    success = 0
    total_time = 0.0
    out_dir = Path(output_dir) if output_dir else src / "output"
    out_dir.mkdir(parents=True, exist_ok=True)

    print(f"批量处理 {total} 张图片 → {out_dir}")
    print("-" * 50)

    for idx, img_path in enumerate(images, 1):
        start = time.perf_counter()
        try:
            item = VisionItem(meta={"source": str(img_path)})
            result = pipe.run(item)
            elapsed = (time.perf_counter() - start) * 1000
            total_time += elapsed
            success += 1

            # 保存可视化结果
            if _VISUALIZATION_KEY in result.artifacts:
                vis_path = out_dir / f"{img_path.stem}_vis.jpg"
                import shutil
                shutil.copy2(result.artifacts[_VISUALIZATION_KEY], vis_path)

            det_count = len(result.detections)
            print(f"  [{idx:>4}/{total}] {img_path.name:<30} {det_count} 目标  {elapsed:>7.1f} ms")

        except Exception as e:
            print(f"  [{idx:>4}/{total}] {img_path.name:<30} ! 失败: {e}")

    avg_time = total_time / success if success else 0
    print("-" * 50)
    print(f"完成: {success}/{total}  平均耗时: {avg_time:.1f} ms")


# ── HTTP 服务模式 ──


def serve_mode(cfg: dict, host: str = "0.0.0.0", port: int = 8080) -> None:
    """启动轻量级 HTTP 推理服务（零额外依赖）。"""
    from http.server import HTTPServer, BaseHTTPRequestHandler
    from urllib.parse import urlparse

    pipe, names = _build_pipe(cfg)

    class VisionHandler(BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            sys.stderr.write(f"[serve] {args[0]} {args[1]} {args[2]}\n")

        def do_GET(self):
            parsed = urlparse(self.path)
            if parsed.path == "/":
                self._html_index()
            elif parsed.path == "/health":
                self._json({"status": "ok", "stages": len(pipe.stages)})
            else:
                self.send_response(404)
                self.end_headers()
                self.wfile.write(b"404 Not Found")

        def do_POST(self):
            if self.path != "/infer":
                self.send_response(404)
                self.end_headers()
                return

            content_len = int(self.headers.get("Content-Length", 0))
            body = self.rfile.read(content_len)
            data = json.loads(body)
            img_path = data.get("image", "")

            if not img_path or not Path(img_path).exists():
                self._json({"error": f"图片不存在: {img_path}"}, status=400)
                return

            start = time.perf_counter()
            try:
                item = VisionItem(meta={"source": img_path})
                result = pipe.run(item)
                elapsed = (time.perf_counter() - start) * 1000

                dets = [
                    {"label": d.label, "score": round(d.score, 4),
                     "box": [round(v, 1) for v in d.box]}
                    for d in result.detections
                ]
                self._json({
                    "detections": dets,
                    "count": len(dets),
                    "elapsed_ms": round(elapsed, 2),
                    "artifacts": result.artifacts,
                })
            except Exception as e:
                self._json({"error": str(e)}, status=500)

        def _json(self, data: dict, status: int = 200):
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()
            self.wfile.write(json.dumps(data, ensure_ascii=False).encode("utf-8"))

        def _html_index(self):
            html = """<!DOCTYPE html>
<html lang="zh-CN">
<head><meta charset="utf-8"><title>Vision Pipeline Server</title>
<style>
  body { font-family: -apple-system, sans-serif; max-width: 800px; margin: 40px auto; }
  pre { background: #f5f5f5; padding: 12px; border-radius: 6px; }
  code { background: #eee; padding: 2px 6px; border-radius: 3px; }
</style></head><body>
<h1>🔍 Vision Pipeline Server</h1>
<p>POST <code>/infer</code> 进行推理</p>
<pre>curl -X POST http://localhost:PORT/infer \\
  -H "Content-Type: application/json" \\
  -d '{"image": "path/to/img.jpg"}'</pre>
<p>GET <code>/health</code> 健康检查</p>
</body></html>"""
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(html.encode("utf-8"))

    server = HTTPServer((host, port), VisionHandler)
    print(f"[serve] 推理服务启动: http://{host}:{port}")
    print(f"   POST /infer  -- 图片推理")
    print(f"   GET  /health -- 健康检查")
    print(f"   GET  /       -- 帮助页")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n服务停止")
        server.server_close()


# ── 入口 ──


def main() -> None:
    ap = argparse.ArgumentParser(description="AI 视觉流水线 — 行业级版本")
    ap.add_argument("--config", default="configs/default.yaml",
                    help="流水线配置文件 (YAML)")
    ap.add_argument("--image", help="输入图片路径")
    ap.add_argument("--batch", help="批量处理目录下的所有图片")
    ap.add_argument("--demo", action="store_true", help="使用合成图做冒烟验证")
    ap.add_argument("--output", help="覆盖配置中的 visualize 输出路径")
    ap.add_argument("--profile", action="store_true",
                    help="启用逐阶段性能分析（生成 HTML 报告）")
    ap.add_argument("--serve", action="store_true", help="启动 HTTP 推理服务")
    ap.add_argument("--port", type=int, default=8080, help="HTTP 服务端口")
    ap.add_argument("--host", default="0.0.0.0", help="HTTP 服务地址")
    ap.add_argument("--list-stages", action="store_true", help="列出已注册的算法节点")
    ap.add_argument("--version", action="store_true", help="显示版本信息")
    ap.add_argument("--diagram", action="store_true", help="显示流水线流程图")
    ap.add_argument("--describe", nargs="?", const="all", help="显示 stage 详细信息")
    ap.add_argument("--check", nargs="?", const="configs/default.yaml", help="验证配置文件")
    args = ap.parse_args()

    # ── 信息模式（不加载配置） ──
    if args.version:
        print(f"{__pipeline_name__} v{__version__}")
        print(f"Stage 数: {len(available())}")
        print(f"Python: {sys.version.split()[0]}")
        print(f"OpenCV: {cv2.__version__}")
        print(f"NumPy: {np.__version__}")
        return

    if args.diagram:
        cfg = _load_config(args.config)
        print(_pipeline_diagram(cfg))
        return

    if args.describe:
        cfg = _load_config(args.config) if args.describe != "all" else None
        print(_describe_stages(cfg))
        return

    if args.check:
        print(_check_config(args.check))
        return

    # ── --list-stages ──
    if args.list_stages:
        names = available()
        print(f"已注册 stage ({len(names)}):")
        for n in names:
            print(f"  - {n}")
        return

    # ── 加载配置 ──
    cfg = _load_config(args.config)

    # ── HTTP 服务模式 ──
    if args.serve:
        serve_mode(cfg, host=args.host, port=args.port)
        return

    # ── 构建流水线 ──
    pipe, stage_names = _build_pipe(cfg, output=args.output)

    # ── 批处理模式 ──
    if args.batch:
        batch_mode(pipe, args.batch, args.output)
        return

    # ── 单图模式 ──
    if args.image:
        process_image(pipe, args.image, output=args.output, profile=args.profile)
        return

    # ── Demo 模式（默认） ──
    start = time.perf_counter()
    item = VisionItem(image=demo_image(), meta={"source": "demo"})

    if args.profile:
        profiled = ProfiledPipeline(pipe, stage_names=stage_names)
        result = profiled.run(item)
        print(profiled.report_text())
        profiled.report_html("outputs/profile.html")
        print(f"\n(HTML 分析报告: outputs/profile.html)")
    else:
        result = pipe.run(item)

    elapsed = (time.perf_counter() - start) * 1000
    print(_result_text(result, elapsed))


if __name__ == "__main__":
    main()
