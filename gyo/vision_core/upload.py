"""在内存中解码浏览器上传，校验格式与尺寸后才展开像素。"""
from io import BytesIO

import cv2
import numpy as np
from PIL import Image, ImageOps

from .types import VisionItem

MAX_BYTES = 10 * 1024 * 1024
MAX_PIXELS = 16_000_000
FORMATS = ("JPEG", "PNG", "BMP", "WEBP")


def decode_upload(body: bytes) -> VisionItem:
    try:
        with Image.open(BytesIO(body), formats=FORMATS) as image:
            if image.width * image.height > MAX_PIXELS or max(image.size) > 8192:
                raise ValueError("图片超过 1600 万像素或单边超过 8192 像素")
            if getattr(image, "is_animated", False):
                raise ValueError("仅支持静态图片")
            rgb = ImageOps.exif_transpose(image).convert("RGB")
    except (OSError, SyntaxError, Image.DecompressionBombError, OverflowError) as exc:
        raise ValueError("无法解码图片，请选择 JPG、PNG、BMP 或 WebP") from exc
    bgr = cv2.cvtColor(np.asarray(rgb), cv2.COLOR_RGB2BGR)
    return VisionItem(image=bgr, meta={"source": "upload", "width": rgb.width, "height": rgb.height})
