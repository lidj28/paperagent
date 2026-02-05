"""PlantUML Rendering Service

渲染服务：PlantUML 图表渲染。

提供：
1. PlantUML 代码转 SVG/PNG
2. 结果缓存（按代码哈希）
3. 支持本地 JAR 或公共 API
"""
import hashlib
import logging
from pathlib import Path
from typing import Literal, Optional
from urllib.parse import quote

import httpx

from src.config import get_settings

logger = logging.getLogger(__name__)


# ==================== Constants ====================

# PlantUML 公共服务器
PLANTUML_SERVER = "https://www.plantuml.com/plantuml"

# 缓存目录
CACHE_SUBDIR = "plantuml_cache"


# ==================== Service ====================

class PlantUMLService:
    """PlantUML 渲染服务"""

    def __init__(self, cache_dir: Optional[Path] = None):
        settings = get_settings()
        self.cache_dir = cache_dir or (settings.data_dir / CACHE_SUBDIR)
        self.cache_dir.mkdir(parents=True, exist_ok=True)

    def _get_code_hash(self, uml_code: str) -> str:
        """计算代码哈希"""
        return hashlib.sha256(uml_code.encode("utf-8")).hexdigest()[:16]

    def _get_cache_path(self, code_hash: str, format: str) -> Path:
        """获取缓存文件路径"""
        return self.cache_dir / f"{code_hash}.{format}"

    def _encode_plantuml(self, uml_code: str) -> str:
        """PlantUML 专用编码（deflate + base64 变体）

        PlantUML 使用特殊的编码方式：
        1. UTF-8 编码
        2. Deflate 压缩
        3. 自定义 Base64 变体
        """
        import zlib

        # UTF-8 编码
        data = uml_code.encode("utf-8")

        # Deflate 压缩
        compressed = zlib.compress(data, 9)[2:-4]  # 去掉 zlib header 和 checksum

        # PlantUML Base64 变体
        # 使用 0-9A-Za-z-_ 而不是标准 Base64
        alphabet = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz-_"

        result = []
        for i in range(0, len(compressed), 3):
            chunk = compressed[i:i+3]
            if len(chunk) == 3:
                b1, b2, b3 = chunk
                result.append(alphabet[b1 >> 2])
                result.append(alphabet[((b1 & 0x3) << 4) | (b2 >> 4)])
                result.append(alphabet[((b2 & 0xF) << 2) | (b3 >> 6)])
                result.append(alphabet[b3 & 0x3F])
            elif len(chunk) == 2:
                b1, b2 = chunk
                result.append(alphabet[b1 >> 2])
                result.append(alphabet[((b1 & 0x3) << 4) | (b2 >> 4)])
                result.append(alphabet[(b2 & 0xF) << 2])
            elif len(chunk) == 1:
                b1 = chunk[0]
                result.append(alphabet[b1 >> 2])
                result.append(alphabet[(b1 & 0x3) << 4])

        return "".join(result)

    async def render(
        self,
        uml_code: str,
        format: Literal["svg", "png"] = "svg",
        *,
        use_cache: bool = True,
    ) -> bytes:
        """渲染 PlantUML 代码

        Args:
            uml_code: PlantUML 源码
            format: 输出格式 (svg, png)
            use_cache: 是否使用缓存

        Returns:
            渲染结果（字节）
        """
        # 检查缓存
        code_hash = self._get_code_hash(uml_code)
        cache_path = self._get_cache_path(code_hash, format)

        if use_cache and cache_path.exists():
            logger.debug("PlantUML cache hit: %s", code_hash)
            return cache_path.read_bytes()

        # 调用 PlantUML 服务
        result = await self._render_via_server(uml_code, format)

        # 写入缓存
        cache_path.write_bytes(result)
        logger.info("PlantUML rendered and cached: %s (%d bytes)", code_hash, len(result))

        return result

    async def _render_via_server(self, uml_code: str, format: str) -> bytes:
        """通过 PlantUML 公共服务器渲染"""
        # 编码 UML 代码
        encoded = self._encode_plantuml(uml_code)

        # 构建 URL
        url = f"{PLANTUML_SERVER}/{format}/{encoded}"

        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.get(url)
            response.raise_for_status()
            return response.content

    def render_sync(
        self,
        uml_code: str,
        format: Literal["svg", "png"] = "svg",
        *,
        use_cache: bool = True,
    ) -> bytes:
        """同步渲染（用于非异步上下文）"""
        import asyncio

        try:
            loop = asyncio.get_event_loop()
        except RuntimeError:
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)

        return loop.run_until_complete(self.render(uml_code, format, use_cache=use_cache))

    def get_cached(self, uml_code: str, format: str = "svg") -> Optional[bytes]:
        """获取缓存的渲染结果"""
        code_hash = self._get_code_hash(uml_code)
        cache_path = self._get_cache_path(code_hash, format)

        if cache_path.exists():
            return cache_path.read_bytes()
        return None

    def clear_cache(self) -> int:
        """清空缓存"""
        count = 0
        for file in self.cache_dir.iterdir():
            if file.is_file():
                file.unlink()
                count += 1
        logger.info("Cleared %d PlantUML cache files", count)
        return count

    def get_cache_stats(self) -> dict:
        """获取缓存统计"""
        files = list(self.cache_dir.iterdir())
        total_size = sum(f.stat().st_size for f in files if f.is_file())
        return {
            "count": len(files),
            "total_size_bytes": total_size,
            "cache_dir": str(self.cache_dir),
        }


# ==================== Utility Functions ====================

def is_plantuml(code: str) -> bool:
    """检测代码是否为 PlantUML"""
    code_lower = code.strip().lower()
    return (
        code_lower.startswith("@startuml") or
        code_lower.startswith("@startmindmap") or
        code_lower.startswith("@startwbs") or
        code_lower.startswith("@startgantt") or
        code_lower.startswith("@startjson") or
        code_lower.startswith("@startyaml") or
        code_lower.startswith("@startsalt") or
        code_lower.startswith("@startditaa")
    )


def wrap_plantuml(code: str) -> str:
    """确保代码有 @startuml/@enduml 包裹"""
    code = code.strip()
    if not code.lower().startswith("@start"):
        code = f"@startuml\n{code}\n@enduml"
    return code
