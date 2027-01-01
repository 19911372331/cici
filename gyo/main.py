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

__version__ = "2.1.0"
__pipeline_name__ = "gyo Vision Pipeline"

import io
import sys

import argparse
import hmac
import json
import os
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from uuid import uuid4

import cv2
import numpy as np
import yaml

import vision_stages  # noqa: F401  import 副作用：注册全部内置 stage
from vision_core import VisionItem, available
from vision_core.batch import batch_manifest, image_files, run_batch, write_record
from vision_core.pipeline import from_steps, parse_steps
from vision_core.profiler import BatchProfile, ProfiledPipeline
from vision_core.stage import validate_params
from vision_core.upload import MAX_BYTES, decode_upload

if sys.stdout and hasattr(sys.stdout, 'encoding') and sys.stdout.encoding:
    enc = sys.stdout.encoding.lower()
    if enc in ('gbk', 'gb2312', 'gb18030'):
        try:
            sys.stdout.reconfigure(encoding='utf-8')
        except (AttributeError, ValueError):
            sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')

_VISUALIZATION_KEY = "visualization"
_IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}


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
    except (yaml.YAMLError, OSError, UnicodeError) as e:
        print(f"! 配置文件格式有误: {e}", file=sys.stderr)
        sys.exit(1)


def _build_pipe(cfg: dict, output: str | None = None) -> tuple:
    """构建流水线，单图模式可覆盖可视化路径。"""
    try:
        steps = parse_steps(cfg)
        names = [name for name, _ in steps]
        if output and "visualize" in names:
            index = names.index("visualize")
            steps[index] = ("visualize", {**steps[index][1], "out": output})
        return from_steps(steps), names
    except (ValueError, KeyError, TypeError, ImportError) as e:
        print(f"! 流水线配置无效: {e}", file=sys.stderr)
        sys.exit(1)


def _pipeline_diagram(cfg: dict) -> str:
    """生成流水线 ASCII 流程图。"""
    names = []
    for name, params in parse_steps(cfg):
        arguments = ", ".join(f"{k}={v}" for k, v in params.items())
        names.append(f"{name}({arguments})" if arguments else name)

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
        "yolo_labels": "导出 YOLO 预标注，默认保留已有标注",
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


def _check_config(path: str) -> bool:
    """校验流水线结构与节点签名，不实例化模型。"""
    try:
        cfg = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
        steps = parse_steps(cfg)
    except (OSError, yaml.YAMLError, ValueError, TypeError) as exc:
        print(f"[FAIL] {path}: {exc}", file=sys.stderr)
        return False

    print(f"[OK] 文件: {path}，Stage 数: {len(steps)}")
    valid = True
    for i, (name, params) in enumerate(steps):
        try:
            validate_params(name, params)
        except (KeyError, TypeError, ValueError) as exc:
            print(f"[FAIL] pipeline[{i}] {name}: {exc}", file=sys.stderr)
            valid = False
        else:
            print(f"[OK] pipeline[{i}] {name}")
    return valid


def _result_text(result: VisionItem, elapsed_ms: float = 0) -> str:
    """生成格式化的检测结果文本。"""
    detections = result.visible_detections()
    lines = [f"检测框数: {len(detections)}"]
    if detections:
        labels = {}
        for d in detections:
            labels[d.label] = labels.get(d.label, 0) + 1
        lines.append(f"类别分布: {', '.join(f'{k}={v}' for k, v in sorted(labels.items()))}")
        lines.append("")
        for d in detections:
            box = tuple(round(v) for v in d.box)
            score = "轮廓候选" if d.is_proposal else f"score={d.score:.2f}"
            lines.append(f"  [{d.label}] {score}  box=({box[0]},{box[1]},{box[2]},{box[3]})")
    if elapsed_ms:
        lines.append(f"")
        lines.append(f"耗时: {elapsed_ms:.1f} ms")
    if _VISUALIZATION_KEY in result.artifacts:
        lines.append(f"可视化: {result.artifacts[_VISUALIZATION_KEY]}")
    if result.artifacts.get("labels"):
        lines.append(f"预标注: {result.artifacts['labels']}")
    return "\n".join(lines)


# ── 核心处理函数 ──


def process_one(pipe, item: VisionItem, profile: bool = False, stage_names=()) -> VisionItem:
    """单图和 demo 共用计时、分析与输出逻辑。"""
    profiler = ProfiledPipeline(pipe, stage_names) if profile else None
    start = time.perf_counter()
    try:
        result = (profiler or pipe).run(item)
    finally:
        elapsed = (time.perf_counter() - start) * 1000
        if profiler:
            print(profiler.report_text())
            try:
                path = profiler.report_html("outputs/profile.html")
                print(f"(HTML 报告: {path})")
            except OSError as exc:
                # 保留原始推理异常，避免被报告写入错误覆盖。
                if profiler.last_profile and profiler.last_profile.item_out is None:
                    print(f"! 无法写入性能报告: {exc}", file=sys.stderr)
                else:
                    raise
    print(_result_text(result, elapsed))
    return result


def process_image(pipe, image_path: str, output: str | None = None,
                  profile: bool = False, stage_names=()) -> VisionItem:
    """从文件路径加载并处理单张图片。"""
    return process_one(pipe, VisionItem(meta={"source": image_path}), profile, stage_names)


_PARALLEL_STAGES = {"load", "resize", "grayscale", "contour_propose",
                    "visualize", "report", "mask", "crop_detections", "yolo_labels"}


def _batch_workers(stage_names, requested: int | None) -> int:
    if not set(stage_names).issubset(_PARALLEL_STAGES):
        if requested and requested > 1:
            print("! YOLO 或自定义节点使用单线程，以避免共享状态冲突", file=sys.stderr)
        return 1
    return requested if requested is not None else min(4, os.cpu_count() or 1)


def batch_mode(pipe, src_dir: str, output_dir: str | None = None, *,
               workers: int = 1, profile: bool = False, stage_names=(),
               recursive: bool = False, retries: int = 0, manifest: bool = False) -> bool:
    """批量处理目录下的所有图片。"""
    src = Path(src_dir)
    if not src.is_dir():
        print(f"! 目录不存在: {src_dir}", file=sys.stderr)
        return False

    out_dir = Path(output_dir) if output_dir else src / "output"
    try:
        images = image_files(src, out_dir, _IMAGE_EXTS, recursive)
    except (ValueError, OSError, RuntimeError) as exc:
        print(f"! 无法扫描目录: {exc}", file=sys.stderr)
        return False
    if not images:
        print(f"! 目录中无图片文件: {src_dir}", file=sys.stderr)
        return False

    total = len(images)
    success = 0
    total_time = 0.0
    try:
        out_dir.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        print(f"! 无法创建输出目录: {exc}", file=sys.stderr)
        return False

    workers = min(workers, total)
    print(f"批量处理 {total} 张图片 → {out_dir}（{workers} 个工作线程）")
    print("-" * 50)
    summary = BatchProfile() if profile else None
    start = time.perf_counter()
    results = run_batch(pipe, images, out_dir, workers, profile, stage_names,
                        root=src, retries=retries)
    destination = out_dir / "manifest.jsonl" if manifest else None
    try:
        with batch_manifest(destination) as stream:
            for idx, result in enumerate(results, 1):
                relative = result.source.relative_to(src)
                if stream:
                    write_record(stream, relative, result)
                if summary:
                    for timings in result.previous_timings:
                        summary.add_timings(timings)
                    summary.add(relative, result.timings, result.error)
                prefix = f"  [{idx:>4}/{total}] {str(relative):<30}"
                if result.attempts > 1:
                    prefix += f"（尝试 {result.attempts} 次）"
                if result.error is not None:
                    print(f"{prefix} ! 失败: {result.error}")
                    continue
                total_time += result.elapsed_ms
                success += 1
                print(f"{prefix} {result.count} 目标  {result.elapsed_ms:>7.1f} ms")
    except OSError as exc:
        print(f"! 无法写入结果清单: {exc}", file=sys.stderr)
        return False
    if destination:
        print(f"结果清单: {destination}")

    seconds = time.perf_counter() - start
    avg_time = total_time / success if success else 0
    rate = success / seconds if seconds else 0
    print("-" * 50)
    print(f"完成: {success}/{total}  平均耗时: {avg_time:.1f} ms  "
          f"总用时: {seconds:.2f} s  吞吐量: {rate:.2f} 张/秒")
    if summary:
        path = out_dir / "profile.html"
        try:
            summary.report_html(path, seconds, workers)
        except OSError as exc:
            print(f"! 无法写入性能报告: {exc}", file=sys.stderr)
            return False
        print(f"(HTML 报告: {path})")
    return success == total


# ── HTTP 服务模式 ──


def _inference_response(result: VisionItem, elapsed_ms: float) -> dict:
    h, w = result.require_image().shape[:2]
    orig_w, orig_h = result.meta.get("original_size", (w, h))
    sx, sy = w / orig_w, h / orig_h
    detections = [
        {"label": d.label, "score": round(d.score, 4), "is_proposal": d.is_proposal,
         "box": [round(v / factor, 1) for v, factor in zip(d.box, (sx, sy, sx, sy))]}
        for d in result.visible_detections()
    ]
    return {
        "detections": detections,
        "count": len(detections),
        "original_size": [orig_w, orig_h],
        "scale": [sx, sy],
        "elapsed_ms": round(elapsed_ms, 2),
        "artifacts": result.artifacts,
    }


def _resolve_image(root: Path, name: str) -> Path:
    relative = Path(name)
    if relative.anchor or ":" in name or ".." in relative.parts or "\x00" in name:
        raise ValueError("请使用图片根目录内的相对路径")
    path = (root / relative).resolve()
    if not path.is_relative_to(root) or path.suffix.lower() not in _IMAGE_EXTS:
        raise ValueError("图片路径或格式不允许")
    if not path.is_file():
        raise ValueError("图片不存在")
    return path


def _create_server(cfg: dict, host: str, port: int, image_root: str) -> HTTPServer:
    root = Path(image_root).resolve()
    if not root.is_dir():
        raise ValueError(f"图片根目录不存在: {root}")
    token = os.environ.get("GYO_API_TOKEN", "").strip()
    if not token and host not in {"127.0.0.1", "localhost"}:
        raise ValueError("监听非本机地址时必须设置 GYO_API_TOKEN")
    pipe, _ = _build_pipe(cfg)
    index = Path(__file__).with_name("web").joinpath("index.html").read_bytes()

    class VisionHandler(BaseHTTPRequestHandler):
        timeout = 10

        def do_GET(self):
            path = self.path.partition("?")[0]
            if path == "/":
                self._html_index()
            elif path == "/health":
                self._json({"status": "ok", "stages": len(pipe.stages)})
            else:
                self._json({"error": "接口不存在"}, 404)

        def do_POST(self):
            if self.path not in ("/infer", "/upload"):
                self._json({"error": "接口不存在"}, 404)
                return
            authorization = self.headers.get("Authorization", "")
            if token and not hmac.compare_digest(authorization.encode(), f"Bearer {token}".encode()):
                self._json({"error": "需要有效的 Bearer 令牌"}, 401)
                return
            upload = self.path == "/upload"
            expected = "application/octet-stream" if upload else "application/json"
            if self.headers.get_content_type() != expected:
                self._json({"error": f"请求必须使用 {expected}"}, 415)
                return
            lengths = self.headers.get_all("Content-Length", [])
            if (len(lengths) != 1 or "Transfer-Encoding" in self.headers
                    or not lengths[0].isascii() or not lengths[0].isdecimal() or len(lengths[0]) > 12):
                self._json({"error": "需要唯一的有效 Content-Length"}, 400)
                return
            length = int(lengths[0])
            if length > (MAX_BYTES if upload else 65536):
                self._json({"error": "图片超过 10 MiB" if upload else "请求体超过 64 KiB"}, 413)
                return
            body = self.rfile.read(length)
            if not body or len(body) != length:
                self._json({"error": "请求体为空或不完整"}, 400)
                return
            if upload:
                try:
                    item = decode_upload(body)
                except ValueError as exc:
                    self._json({"error": str(exc)}, 400)
                    return
                self._infer(item)
                return
            try:
                data = json.loads(body.decode("utf-8"))
                if not isinstance(data, dict) or not isinstance(data.get("image"), str):
                    raise ValueError
            except (ValueError, RecursionError):
                self._json({"error": "请提供包含 image 字符串的有效 JSON"}, 400)
                return
            try:
                img_path = _resolve_image(root, data["image"])
            except (OSError, RuntimeError, ValueError):
                self._json({"error": "图片不存在或路径不允许"}, 400)
                return

            self._infer(VisionItem(meta={"source": str(img_path)}))

        def _infer(self, item: VisionItem):
            start = time.perf_counter()
            try:
                request_id = uuid4().hex
                item = item.with_(meta={**item.meta, "request_id": request_id})
                result = pipe.run(item)
                response = _inference_response(result, (time.perf_counter() - start) * 1000)
                response["request_id"] = request_id
            except FileNotFoundError:
                self._json({"error": "无法读取图片"}, 400)
                return
            except Exception as exc:
                self.log_error("推理失败: %s", exc)
                self._json({"error": "推理失败，请检查服务端日志"}, 500)
                return
            self._json(response)

        def _json(self, data: dict, status: int = 200):
            payload = json.dumps(data, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def _html_index(self):
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(index)))
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(index)

    return HTTPServer((host, port), VisionHandler)


def serve_mode(cfg: dict, host: str = "127.0.0.1", port: int = 8080,
               image_root: str = ".") -> None:
    try:
        server = _create_server(cfg, host, port, image_root)
    except (ValueError, OSError) as exc:
        sys.exit(f"! 服务启动失败: {exc}")
    print(f"[serve] 推理服务启动: http://{host}:{port}")
    print(f"   POST /infer  -- 图片推理")
    print(f"   GET  /health -- 健康检查")
    print("   POST /upload -- 图片上传推理")
    print("   GET  /       -- 检测工作台")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n服务停止")
    finally:
        server.server_close()


# ── 入口 ──


def main() -> None:
    ap = argparse.ArgumentParser(description="AI 视觉流水线 — 行业级版本")
    ap.add_argument("--config", default="configs/default.yaml",
                    help="流水线配置文件 (YAML)")
    ap.add_argument("--image", help="输入图片路径")
    ap.add_argument("--batch", help="批量处理目录下的所有图片")
    ap.add_argument("--recursive", action="store_true", help="递归扫描子目录并保留相对路径")
    ap.add_argument("--retries", type=int, choices=range(6), help="每张失败图片额外重试次数（默认 0）")
    ap.add_argument("--manifest", action="store_true", help="在批处理输出目录生成 manifest.jsonl")
    ap.add_argument("--workers", type=int, help="批处理线程数，传统 CV 默认最多 4 个，1 为串行")
    ap.add_argument("--demo", action="store_true", help="使用合成图做冒烟验证")
    ap.add_argument("--output", help="单图可视化文件路径，批处理时为输出目录")
    ap.add_argument("--profile", action="store_true",
                    help="启用逐阶段性能分析（生成 HTML 报告）")
    ap.add_argument("--serve", action="store_true", help="启动 HTTP 推理服务")
    ap.add_argument("--port", type=int, default=8080, help="HTTP 服务端口")
    ap.add_argument("--host", default="127.0.0.1", help="HTTP 服务地址")
    ap.add_argument("--image-root", default=".", help="HTTP 推理允许读取的图片根目录")
    ap.add_argument("--list-stages", action="store_true", help="列出已注册的算法节点")
    ap.add_argument("--version", action="store_true", help="显示版本信息")
    ap.add_argument("--diagram", action="store_true", help="显示流水线流程图")
    ap.add_argument("--describe", nargs="?", const="all", help="显示 stage 详细信息")
    ap.add_argument("--check", nargs="?", const="", help="验证配置文件，省略路径时使用 --config")
    args = ap.parse_args()
    if not args.batch and (args.recursive or args.manifest or args.retries is not None):
        ap.error("--recursive、--manifest 和 --retries 仅适用于 --batch")
    if args.workers is not None and (args.workers < 1 or not args.batch):
        ap.error("--workers 必须是正整数并与 --batch 一起使用")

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
        try:
            print(_pipeline_diagram(cfg))
        except (ValueError, TypeError) as exc:
            sys.exit(f"! 流水线配置无效: {exc}")
        return

    if args.describe:
        cfg = _load_config(args.config) if args.describe != "all" else None
        print(_describe_stages(cfg))
        return

    if args.check is not None:
        if not _check_config(args.check or args.config):
            sys.exit(1)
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
        serve_mode(cfg, host=args.host, port=args.port, image_root=args.image_root)
        return

    # ── 构建流水线 ──
    pipe, stage_names = _build_pipe(cfg, output=None if args.batch else args.output)

    # ── 批处理模式 ──
    if args.batch:
        workers = _batch_workers(stage_names, args.workers)
        if not batch_mode(pipe, args.batch, args.output, workers=workers,
                          profile=args.profile, stage_names=stage_names, recursive=args.recursive,
                          retries=args.retries or 0, manifest=args.manifest):
            sys.exit(1)
        return

    # ── 单图模式 ──
    if args.image:
        try:
            process_image(pipe, args.image, profile=args.profile, stage_names=stage_names)
        except (OSError, ValueError, cv2.error) as exc:
            sys.exit(f"! 图片处理失败: {exc}")
        return

    # ── Demo 模式（默认） ──
    item = VisionItem(image=demo_image(), meta={"source": "demo"})
    try:
        process_one(pipe, item, args.profile, stage_names)
    except (OSError, ValueError, cv2.error) as exc:
        sys.exit(f"! 演示处理失败: {exc}")


if __name__ == "__main__":
    main()
