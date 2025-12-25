"""
Crawler Cache Service

提供爬虫结果缓存，避免短时间内重复请求相同数据。
"""
import json
import hashlib
from pathlib import Path
from datetime import datetime, timedelta, date
from typing import Any

from src.config import get_settings


class DateTimeEncoder(json.JSONEncoder):
    """自定义 JSON 编码器，处理 datetime 对象"""

    def default(self, obj):
        if isinstance(obj, datetime):
            return obj.isoformat()
        elif isinstance(obj, date):
            return obj.isoformat()
        return super().default(obj)


class CrawlerCache:
    """
    爬虫结果缓存

    特性：
    - 基于文件的持久化缓存
    - 可配置的 TTL（生存时间）
    - 按数据源分类管理
    - 自动过期清理
    """

    def __init__(self, cache_dir: Path | None = None, ttl_hours: int | None = None):
        """
        初始化缓存

        Args:
            cache_dir: 缓存目录，默认使用配置中的 cache_path
            ttl_hours: 缓存生存时间（小时），默认 24 小时
        """
        settings = get_settings()
        self.cache_dir = cache_dir or settings.pdf.cache_path / "crawler"
        self.ttl = timedelta(hours=ttl_hours or 24)
        self.cache_dir.mkdir(parents=True, exist_ok=True)

        # 统计信息
        self._hits = 0
        self._misses = 0

    def _get_cache_key(self, source: str, action: str, params: dict) -> str:
        """
        生成缓存键

        Args:
            source: 数据源名称
            action: 操作类型 (fetch_latest, search)
            params: 请求参数

        Returns:
            MD5 哈希作为缓存键
        """
        # 规范化参数，确保相同参数生成相同的键
        normalized_params = {k: v for k, v in sorted(params.items()) if v is not None}
        content = f"{source}:{action}:{json.dumps(normalized_params, sort_keys=True)}"
        return hashlib.md5(content.encode()).hexdigest()

    def _get_cache_path(self, key: str) -> Path:
        """获取缓存文件路径"""
        # 按前两位分目录，避免单目录文件过多
        subdir = key[:2]
        return self.cache_dir / subdir / f"{key}.json"

    def get(self, source: str, action: str, params: dict) -> list[dict] | None:
        """
        获取缓存

        Args:
            source: 数据源名称
            action: 操作类型
            params: 请求参数

        Returns:
            缓存的论文列表，未命中返回 None
        """
        key = self._get_cache_key(source, action, params)
        path = self._get_cache_path(key)

        if not path.exists():
            self._misses += 1
            return None

        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            cached_at = datetime.fromisoformat(data["cached_at"])

            # 检查是否过期
            if datetime.now() - cached_at > self.ttl:
                path.unlink(missing_ok=True)
                self._misses += 1
                return None

            self._hits += 1
            return data["papers"]

        except (json.JSONDecodeError, KeyError, ValueError):
            # 缓存文件损坏，删除
            path.unlink(missing_ok=True)
            self._misses += 1
            return None

    def set(
        self,
        source: str,
        action: str,
        params: dict,
        papers: list[dict],
    ) -> None:
        """
        设置缓存

        Args:
            source: 数据源名称
            action: 操作类型
            params: 请求参数
            papers: 论文列表（字典格式）
        """
        key = self._get_cache_key(source, action, params)
        path = self._get_cache_path(key)

        # 确保目录存在
        path.parent.mkdir(parents=True, exist_ok=True)

        data = {
            "cached_at": datetime.now().isoformat(),
            "source": source,
            "action": action,
            "params": params,
            "count": len(papers),
            "papers": papers,
        }

        try:
            path.write_text(
                json.dumps(data, ensure_ascii=False, indent=2, cls=DateTimeEncoder),
                encoding="utf-8"
            )
        except OSError:
            # 写入失败，忽略
            pass

    def invalidate(self, source: str, action: str, params: dict) -> bool:
        """
        使特定缓存失效

        Returns:
            是否成功删除
        """
        key = self._get_cache_key(source, action, params)
        path = self._get_cache_path(key)

        if path.exists():
            path.unlink()
            return True
        return False

    def clear(self, source: str | None = None) -> int:
        """
        清除缓存

        Args:
            source: 仅清除指定数据源的缓存，None 表示全部清除

        Returns:
            清除的缓存数量
        """
        count = 0

        for subdir in self.cache_dir.iterdir():
            if not subdir.is_dir():
                continue

            for path in subdir.glob("*.json"):
                should_delete = True

                if source:
                    try:
                        data = json.loads(path.read_text(encoding="utf-8"))
                        if data.get("source") != source:
                            should_delete = False
                    except (json.JSONDecodeError, OSError):
                        pass

                if should_delete:
                    try:
                        path.unlink()
                        count += 1
                    except OSError:
                        pass

        return count

    def cleanup_expired(self) -> int:
        """
        清理过期缓存

        Returns:
            清理的缓存数量
        """
        count = 0
        now = datetime.now()

        for subdir in self.cache_dir.iterdir():
            if not subdir.is_dir():
                continue

            for path in subdir.glob("*.json"):
                try:
                    data = json.loads(path.read_text(encoding="utf-8"))
                    cached_at = datetime.fromisoformat(data["cached_at"])

                    if now - cached_at > self.ttl:
                        path.unlink()
                        count += 1

                except (json.JSONDecodeError, KeyError, ValueError, OSError):
                    # 损坏的缓存文件，删除
                    try:
                        path.unlink()
                        count += 1
                    except OSError:
                        pass

        return count

    def get_stats(self) -> dict[str, Any]:
        """
        获取缓存统计

        Returns:
            统计信息字典
        """
        total_files = 0
        total_size = 0
        by_source: dict[str, int] = {}

        for subdir in self.cache_dir.iterdir():
            if not subdir.is_dir():
                continue

            for path in subdir.glob("*.json"):
                total_files += 1
                total_size += path.stat().st_size

                try:
                    data = json.loads(path.read_text(encoding="utf-8"))
                    source = data.get("source", "unknown")
                    by_source[source] = by_source.get(source, 0) + 1
                except (json.JSONDecodeError, OSError):
                    pass

        total_requests = self._hits + self._misses
        hit_rate = self._hits / total_requests if total_requests > 0 else 0

        return {
            "total_files": total_files,
            "total_size_bytes": total_size,
            "total_size_mb": round(total_size / (1024 * 1024), 2),
            "by_source": by_source,
            "hits": self._hits,
            "misses": self._misses,
            "hit_rate": round(hit_rate, 3),
        }


# 全局缓存实例
_cache: CrawlerCache | None = None


def get_crawler_cache() -> CrawlerCache:
    """获取全局缓存实例"""
    global _cache
    if _cache is None:
        _cache = CrawlerCache()
    return _cache
