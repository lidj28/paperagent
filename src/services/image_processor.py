"""Image Processor Service

渲染服务：图片处理。

提供：
1. 缩略图生成
2. 格式转换
3. 图片压缩
4. 基本信息提取
"""
import io
import logging
from pathlib import Path
from typing import Literal, Optional, Tuple

from src.config import get_settings

logger = logging.getLogger(__name__)


# ==================== Constants ====================

SUPPORTED_FORMATS = {"png", "jpeg", "jpg", "webp", "gif", "bmp"}
DEFAULT_THUMBNAIL_SIZE = (200, 200)
DEFAULT_QUALITY = 85


# ==================== Service ====================

class ImageProcessorService:
    """图片处理服务"""

    def __init__(self, cache_dir: Optional[Path] = None):
        settings = get_settings()
        self.cache_dir = cache_dir or (settings.data_dir / "image_cache")
        self.cache_dir.mkdir(parents=True, exist_ok=True)

    def _get_pillow(self):
        """延迟导入 Pillow"""
        try:
            from PIL import Image
            return Image
        except ImportError:
            raise ImportError("Pillow is required for image processing. Install with: pip install Pillow")

    def get_info(self, image_path: Path) -> dict:
        """获取图片信息

        Args:
            image_path: 图片路径

        Returns:
            {width, height, format, mode, size_bytes}
        """
        Image = self._get_pillow()

        with Image.open(image_path) as img:
            return {
                "width": img.width,
                "height": img.height,
                "format": img.format,
                "mode": img.mode,
                "size_bytes": image_path.stat().st_size,
            }

    def get_info_from_bytes(self, image_data: bytes) -> dict:
        """从字节获取图片信息"""
        Image = self._get_pillow()

        with Image.open(io.BytesIO(image_data)) as img:
            return {
                "width": img.width,
                "height": img.height,
                "format": img.format,
                "mode": img.mode,
                "size_bytes": len(image_data),
            }

    def generate_thumbnail(
        self,
        image_path: Path,
        size: Tuple[int, int] = DEFAULT_THUMBNAIL_SIZE,
        *,
        output_format: str = "png",
        quality: int = DEFAULT_QUALITY,
    ) -> bytes:
        """生成缩略图

        Args:
            image_path: 源图片路径
            size: 缩略图尺寸 (width, height)
            output_format: 输出格式
            quality: JPEG/WebP 质量

        Returns:
            缩略图字节
        """
        Image = self._get_pillow()

        with Image.open(image_path) as img:
            # 转换模式（处理 RGBA -> RGB）
            if img.mode in ("RGBA", "P") and output_format.lower() in ("jpeg", "jpg"):
                img = img.convert("RGB")

            # 生成缩略图（保持比例）
            img.thumbnail(size, Image.Resampling.LANCZOS)

            # 输出
            buffer = io.BytesIO()
            save_kwargs = {"format": output_format.upper()}
            if output_format.lower() in ("jpeg", "jpg", "webp"):
                save_kwargs["quality"] = quality

            img.save(buffer, **save_kwargs)
            return buffer.getvalue()

    def generate_thumbnail_from_bytes(
        self,
        image_data: bytes,
        size: Tuple[int, int] = DEFAULT_THUMBNAIL_SIZE,
        *,
        output_format: str = "png",
        quality: int = DEFAULT_QUALITY,
    ) -> bytes:
        """从字节生成缩略图"""
        Image = self._get_pillow()

        with Image.open(io.BytesIO(image_data)) as img:
            if img.mode in ("RGBA", "P") and output_format.lower() in ("jpeg", "jpg"):
                img = img.convert("RGB")

            img.thumbnail(size, Image.Resampling.LANCZOS)

            buffer = io.BytesIO()
            save_kwargs = {"format": output_format.upper()}
            if output_format.lower() in ("jpeg", "jpg", "webp"):
                save_kwargs["quality"] = quality

            img.save(buffer, **save_kwargs)
            return buffer.getvalue()

    def convert_format(
        self,
        image_path: Path,
        output_format: str,
        *,
        quality: int = DEFAULT_QUALITY,
    ) -> bytes:
        """转换图片格式

        Args:
            image_path: 源图片路径
            output_format: 目标格式
            quality: JPEG/WebP 质量

        Returns:
            转换后的图片字节
        """
        Image = self._get_pillow()

        with Image.open(image_path) as img:
            # 处理模式转换
            if img.mode in ("RGBA", "P") and output_format.lower() in ("jpeg", "jpg"):
                img = img.convert("RGB")

            buffer = io.BytesIO()
            save_kwargs = {"format": output_format.upper()}
            if output_format.lower() in ("jpeg", "jpg", "webp"):
                save_kwargs["quality"] = quality

            img.save(buffer, **save_kwargs)
            return buffer.getvalue()

    def compress(
        self,
        image_path: Path,
        *,
        max_size_kb: int = 500,
        min_quality: int = 30,
    ) -> bytes:
        """压缩图片

        Args:
            image_path: 源图片路径
            max_size_kb: 目标最大大小 (KB)
            min_quality: 最低质量

        Returns:
            压缩后的图片字节
        """
        Image = self._get_pillow()

        with Image.open(image_path) as img:
            # 确定输出格式
            output_format = img.format or "JPEG"
            if output_format.upper() == "PNG":
                output_format = "JPEG"  # PNG 不支持质量压缩

            if img.mode in ("RGBA", "P"):
                img = img.convert("RGB")

            # 二分查找最佳质量
            quality = 85
            max_size_bytes = max_size_kb * 1024

            while quality >= min_quality:
                buffer = io.BytesIO()
                img.save(buffer, format=output_format, quality=quality)

                if buffer.tell() <= max_size_bytes:
                    return buffer.getvalue()

                quality -= 10

            # 返回最低质量结果
            buffer = io.BytesIO()
            img.save(buffer, format=output_format, quality=min_quality)
            return buffer.getvalue()

    def resize(
        self,
        image_path: Path,
        width: Optional[int] = None,
        height: Optional[int] = None,
        *,
        maintain_aspect: bool = True,
        output_format: Optional[str] = None,
        quality: int = DEFAULT_QUALITY,
    ) -> bytes:
        """调整图片尺寸

        Args:
            image_path: 源图片路径
            width: 目标宽度
            height: 目标高度
            maintain_aspect: 保持宽高比
            output_format: 输出格式（默认保持原格式）
            quality: JPEG/WebP 质量

        Returns:
            调整后的图片字节
        """
        Image = self._get_pillow()

        with Image.open(image_path) as img:
            original_width, original_height = img.size
            output_format = output_format or img.format or "PNG"

            # 计算目标尺寸
            if maintain_aspect:
                if width and height:
                    # 按比例缩放到不超过指定尺寸
                    ratio = min(width / original_width, height / original_height)
                    new_width = int(original_width * ratio)
                    new_height = int(original_height * ratio)
                elif width:
                    ratio = width / original_width
                    new_width = width
                    new_height = int(original_height * ratio)
                elif height:
                    ratio = height / original_height
                    new_width = int(original_width * ratio)
                    new_height = height
                else:
                    new_width, new_height = original_width, original_height
            else:
                new_width = width or original_width
                new_height = height or original_height

            # 调整尺寸
            resized = img.resize((new_width, new_height), Image.Resampling.LANCZOS)

            # 处理模式转换
            if resized.mode in ("RGBA", "P") and output_format.upper() in ("JPEG", "JPG"):
                resized = resized.convert("RGB")

            # 输出
            buffer = io.BytesIO()
            save_kwargs = {"format": output_format.upper()}
            if output_format.upper() in ("JPEG", "JPG", "WEBP"):
                save_kwargs["quality"] = quality

            resized.save(buffer, **save_kwargs)
            return buffer.getvalue()

    def crop(
        self,
        image_path: Path,
        left: int,
        top: int,
        right: int,
        bottom: int,
        *,
        output_format: Optional[str] = None,
        quality: int = DEFAULT_QUALITY,
    ) -> bytes:
        """裁剪图片

        Args:
            image_path: 源图片路径
            left, top, right, bottom: 裁剪区域
            output_format: 输出格式
            quality: JPEG/WebP 质量

        Returns:
            裁剪后的图片字节
        """
        Image = self._get_pillow()

        with Image.open(image_path) as img:
            output_format = output_format or img.format or "PNG"

            cropped = img.crop((left, top, right, bottom))

            if cropped.mode in ("RGBA", "P") and output_format.upper() in ("JPEG", "JPG"):
                cropped = cropped.convert("RGB")

            buffer = io.BytesIO()
            save_kwargs = {"format": output_format.upper()}
            if output_format.upper() in ("JPEG", "JPG", "WEBP"):
                save_kwargs["quality"] = quality

            cropped.save(buffer, **save_kwargs)
            return buffer.getvalue()


# ==================== Utility Functions ====================

def is_supported_image(filename: str) -> bool:
    """检查是否为支持的图片格式"""
    ext = Path(filename).suffix.lower().lstrip(".")
    return ext in SUPPORTED_FORMATS


def get_mime_type(format: str) -> str:
    """获取图片格式的 MIME 类型"""
    format_lower = format.lower()
    mime_map = {
        "png": "image/png",
        "jpeg": "image/jpeg",
        "jpg": "image/jpeg",
        "webp": "image/webp",
        "gif": "image/gif",
        "bmp": "image/bmp",
    }
    return mime_map.get(format_lower, "application/octet-stream")
