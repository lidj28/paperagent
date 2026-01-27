"""Safe File Operations

Phase 4 质量保障：安全的文件操作工具。

提供：
1. 原子文件写入（防止部分写入导致的数据损坏）
2. 安全的文件读取（带编码检测）
3. 文件锁机制
"""
import os
import tempfile
import shutil
import logging
from pathlib import Path
from typing import Union, Optional
from contextlib import contextmanager
import threading

# 平台特定的文件锁导入
if os.name != 'nt':
    import fcntl
else:
    fcntl = None

if os.name == 'nt':
    import msvcrt
else:
    msvcrt = None

logger = logging.getLogger(__name__)


# =============================================================================
# 原子文件写入
# =============================================================================

def atomic_write(
    file_path: Union[str, Path],
    content: Union[str, bytes],
    encoding: str = "utf-8",
    mode: str = "w",
) -> bool:
    """原子写入文件

    使用临时文件 + rename 策略，确保写入要么完全成功，要么完全失败。

    Args:
        file_path: 目标文件路径
        content: 要写入的内容（字符串或字节）
        encoding: 编码（仅对字符串有效）
        mode: 写入模式，'w' 为文本，'wb' 为二进制

    Returns:
        True 如果成功，False 如果失败
    """
    file_path = Path(file_path)

    # 确保父目录存在
    file_path.parent.mkdir(parents=True, exist_ok=True)

    # 创建临时文件（同一目录下，确保同一文件系统）
    fd, temp_path = tempfile.mkstemp(
        dir=file_path.parent,
        prefix=f".{file_path.name}.",
        suffix=".tmp"
    )

    try:
        # 写入临时文件
        if isinstance(content, bytes) or mode == "wb":
            with os.fdopen(fd, "wb") as f:
                f.write(content if isinstance(content, bytes) else content.encode(encoding))
        else:
            with os.fdopen(fd, "w", encoding=encoding) as f:
                f.write(content)

        # 原子重命名
        # Windows 下需要先删除目标文件
        if os.name == 'nt' and file_path.exists():
            os.replace(temp_path, str(file_path))
        else:
            os.rename(temp_path, str(file_path))

        return True

    except Exception as e:
        logger.error(f"Atomic write failed for {file_path}: {e}")
        # 清理临时文件
        try:
            os.unlink(temp_path)
        except OSError:
            pass
        return False


def atomic_write_json(
    file_path: Union[str, Path],
    data: dict,
    indent: int = 2,
    ensure_ascii: bool = False,
) -> bool:
    """原子写入 JSON 文件

    Args:
        file_path: 目标文件路径
        data: 要写入的字典数据
        indent: 缩进空格数
        ensure_ascii: 是否转义非 ASCII 字符

    Returns:
        True 如果成功，False 如果失败
    """
    import json

    try:
        content = json.dumps(data, indent=indent, ensure_ascii=ensure_ascii)
        return atomic_write(file_path, content, encoding="utf-8")
    except (TypeError, ValueError) as e:
        logger.error(f"JSON serialization failed: {e}")
        return False


# =============================================================================
# 文件锁
# =============================================================================

class FileLock:
    """跨平台文件锁

    Usage:
        with FileLock("data.json"):
            # 读写文件
            ...
    """

    def __init__(self, file_path: Union[str, Path], timeout: float = 10.0):
        """
        Args:
            file_path: 要锁定的文件路径
            timeout: 获取锁的超时时间（秒）
        """
        self.file_path = Path(file_path)
        self.lock_path = self.file_path.with_suffix(self.file_path.suffix + ".lock")
        self.timeout = timeout
        self._fd: Optional[int] = None

    def __enter__(self):
        self.acquire()
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.release()
        return False

    def acquire(self) -> bool:
        """获取文件锁"""
        import time

        start_time = time.monotonic()

        while True:
            try:
                # 创建锁文件
                self._fd = os.open(
                    str(self.lock_path),
                    os.O_CREAT | os.O_EXCL | os.O_WRONLY,
                    0o644
                )
                return True

            except FileExistsError:
                # 锁文件已存在，检查是否超时
                if time.monotonic() - start_time > self.timeout:
                    raise TimeoutError(f"Could not acquire lock for {self.file_path}")
                time.sleep(0.1)
            except Exception as e:
                logger.error(f"Failed to acquire lock: {e}")
                raise

    def release(self) -> None:
        """释放文件锁"""
        if self._fd is not None:
            try:
                os.close(self._fd)
            except OSError:
                pass
            self._fd = None

        try:
            os.unlink(str(self.lock_path))
        except OSError:
            pass


@contextmanager
def file_lock(file_path: Union[str, Path], timeout: float = 10.0):
    """文件锁上下文管理器

    Usage:
        with file_lock("data.json"):
            # 读写文件
            ...
    """
    lock = FileLock(file_path, timeout)
    try:
        lock.acquire()
        yield lock
    finally:
        lock.release()


# =============================================================================
# 安全文件读取
# =============================================================================

def safe_read(
    file_path: Union[str, Path],
    encoding: str = "utf-8",
    default: str = "",
    max_size: int = 100 * 1024 * 1024,  # 100MB
) -> str:
    """安全读取文件

    Args:
        file_path: 文件路径
        encoding: 编码
        default: 文件不存在或读取失败时的默认值
        max_size: 最大允许的文件大小（字节）

    Returns:
        文件内容或默认值
    """
    file_path = Path(file_path)

    if not file_path.exists():
        return default

    # 检查文件大小
    try:
        size = file_path.stat().st_size
        if size > max_size:
            logger.warning(f"File {file_path} exceeds max size ({size} > {max_size})")
            return default
    except OSError as e:
        logger.error(f"Failed to stat file {file_path}: {e}")
        return default

    try:
        return file_path.read_text(encoding=encoding)
    except UnicodeDecodeError:
        # 尝试其他编码
        for alt_encoding in ["utf-8-sig", "gbk", "gb2312", "latin-1"]:
            try:
                return file_path.read_text(encoding=alt_encoding)
            except UnicodeDecodeError:
                continue
        logger.error(f"Failed to decode file {file_path}")
        return default
    except Exception as e:
        logger.error(f"Failed to read file {file_path}: {e}")
        return default


def safe_read_json(
    file_path: Union[str, Path],
    default: Optional[dict] = None,
) -> Optional[dict]:
    """安全读取 JSON 文件

    Args:
        file_path: 文件路径
        default: 文件不存在或解析失败时的默认值

    Returns:
        解析后的字典或默认值
    """
    import json

    if default is None:
        default = {}

    content = safe_read(file_path)
    if not content:
        return default

    try:
        return json.loads(content)
    except json.JSONDecodeError as e:
        logger.error(f"Failed to parse JSON from {file_path}: {e}")
        return default


# =============================================================================
# 安全备份
# =============================================================================

def backup_file(
    file_path: Union[str, Path],
    backup_dir: Optional[Union[str, Path]] = None,
    max_backups: int = 5,
) -> Optional[Path]:
    """创建文件备份

    Args:
        file_path: 要备份的文件
        backup_dir: 备份目录，默认为文件所在目录
        max_backups: 最大备份数量

    Returns:
        备份文件路径，如果失败返回 None
    """
    from datetime import datetime

    file_path = Path(file_path)
    if not file_path.exists():
        return None

    if backup_dir is None:
        backup_dir = file_path.parent / "backups"
    else:
        backup_dir = Path(backup_dir)

    backup_dir.mkdir(parents=True, exist_ok=True)

    # 生成备份文件名
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    backup_name = f"{file_path.stem}_{timestamp}{file_path.suffix}"
    backup_path = backup_dir / backup_name

    try:
        shutil.copy2(str(file_path), str(backup_path))
        logger.info(f"Created backup: {backup_path}")

        # 清理旧备份
        _cleanup_old_backups(backup_dir, file_path.stem, max_backups)

        return backup_path

    except Exception as e:
        logger.error(f"Failed to create backup: {e}")
        return None


def _cleanup_old_backups(
    backup_dir: Path,
    file_stem: str,
    max_backups: int,
) -> None:
    """清理旧备份文件"""
    # 获取所有相关备份
    pattern = f"{file_stem}_*"
    backups = sorted(backup_dir.glob(pattern), key=lambda p: p.stat().st_mtime)

    # 删除超出数量的旧备份
    while len(backups) > max_backups:
        old_backup = backups.pop(0)
        try:
            old_backup.unlink()
            logger.info(f"Removed old backup: {old_backup}")
        except OSError as e:
            logger.warning(f"Failed to remove old backup {old_backup}: {e}")


# =============================================================================
# 导出
# =============================================================================

__all__ = [
    "atomic_write",
    "atomic_write_json",
    "FileLock",
    "file_lock",
    "safe_read",
    "safe_read_json",
    "backup_file",
]
