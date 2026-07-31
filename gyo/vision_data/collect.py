"""数据采集：把来源图片归档到 data/raw 并维护清单。

来源策略按业务扩展（本地上传 / 相机 / 爬虫），默认实现为本地目录导入。
"""
from __future__ import annotations

import csv
import shutil
from datetime import datetime
from pathlib import Path

IMG_EXTS = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}


def _is_image(p: Path) -> bool:
    """判断文件是否为支持的图片格式（小写后缀检查）。"""
    return p.is_file() and p.suffix.lower() in IMG_EXTS


def collect_from_dir(src: str | Path, dst: str | Path = "data/raw") -> Path:
    """把 src 目录下的图片拷入 dst，并追加写 manifest.csv。

    使用生成器遍历目录减少内存占用；
    若 dst 已作为文件名被占用则避免覆盖，自动加后缀。
    """
    src, dst = Path(src), Path(dst)
    if not src.is_dir():
        raise NotADirectoryError(f"采集源不存在: {src}")

    # 若 dst 是已存在的文件，自动调整为相邻目录名
    if dst.exists() and not dst.is_dir():
        dst = dst.parent / (dst.name + "_dir")
    dst.mkdir(parents=True, exist_ok=True)

    manifest = dst / "manifest.csv"
    need_header = not manifest.exists()

    rows: list[tuple[str, str]] = []
    for p in src.rglob("*"):
        if not _is_image(p):
            continue
        target = dst / p.name
        # 同名文件已存在则跳过（不覆盖）
        if target.exists():
            continue
        try:
            shutil.copy2(p, target)
        except OSError:
            continue  # 权限/磁盘不足时跳过单个文件
        rows.append((p.name, datetime.now().isoformat(timespec="seconds")))

    if not rows and not need_header:
        return manifest  # 无新文件，manifest 已存在，直接返回

    with manifest.open("a", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        if need_header:
            w.writerow(["filename", "imported_at"])
        w.writerows(rows)
    return manifest