"""Skills Registry Service

扫描 `.claude/skills/*/SKILL.md`，解析 YAML front-matter **并保留正文**，
同时递归索引 references/ scripts/ assets/ 三个资源目录，供：

- `load_skill` / `read_skill_file` 两个内置工具做渐进式加载（见 skill_tool.py）
- `/api/skills/registry*` 路由给前端预览

降级策略：
- 解析失败的文件会被跳过，不影响其他技能
- 缺失字段使用默认值：allowedTools=[] / license="Unknown" / author="Unknown" /
  version=None / references|scripts|assets 由目录扫描得到 / enabled=True
"""
import logging
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

import yaml

logger = logging.getLogger(__name__)

# 允许读取的技能包内文件扩展名（纯文本类；二进制一律拒绝）
ALLOWED_EXTENSIONS: set[str] = {
    ".md", ".txt", ".json", ".yaml", ".yml", ".py",
    ".tex", ".sty", ".csv", ".toml", ".cfg", ".sh",
}

# 资源目录 → 扫描时的扩展名限制（None 表示用全量白名单）
_RESOURCE_DIRS: dict[str, Optional[set[str]]] = {
    "references": {".md", ".txt"},
    "scripts": {".py", ".sh"},
    "assets": None,
}


class SkillResourceError(Exception):
    """技能资源读取失败（不存在 / 越界 / 类型不允许）"""


@dataclass
class Skill:
    """技能元数据模型

    path/body 只在后端内部使用，不进 `to_dict()`（列表接口不该背着几十 KB 正文）。
    """
    name: str
    description: str
    allowedTools: list[str] = field(default_factory=list)
    license: str = "Unknown"
    author: str = "Unknown"
    version: Optional[str] = None
    references: list[str] = field(default_factory=list)
    scripts: list[str] = field(default_factory=list)
    assets: list[str] = field(default_factory=list)
    enabled: bool = True
    path: Optional[Path] = None
    body: str = ""

    def rel_path(self) -> str:
        """相对项目根的目录路径（给前端展示用，Windows 下也统一成 /）"""
        if not self.path:
            return ""
        try:
            root = Path(__file__).resolve().parent.parent.parent
            return self.path.resolve().relative_to(root).as_posix()
        except ValueError:
            return self.path.as_posix()

    def to_dict(self) -> dict:
        """转换为字典，用于 JSON 序列化"""
        return {
            "name": self.name,
            "description": self.description,
            "allowedTools": self.allowedTools,
            "license": self.license,
            "author": self.author,
            "version": self.version,
            "references": self.references,
            "scripts": self.scripts,
            "assets": self.assets,
            "enabled": self.enabled,
            "path": self.rel_path(),
        }


class SkillsRegistry:
    """技能注册表服务

    扫描 .claude/skills/ 目录，解析 SKILL.md 的元数据与正文。
    """

    def __init__(self, skills_dir: Optional[Path] = None):
        """初始化技能注册表

        Args:
            skills_dir: 技能目录路径，默认为项目根目录下的 .claude/skills/
        """
        if skills_dir is None:
            # 从当前文件向上找到项目根目录
            current = Path(__file__).resolve()
            project_root = current.parent.parent.parent  # src/services -> src -> project_root
            skills_dir = project_root / ".claude" / "skills"

        self.skills_dir = skills_dir
        self._cache: dict[str, Skill] = {}
        self._loaded = False

    def _parse_yaml_frontmatter(self, content: str) -> tuple[Optional[dict], str]:
        """解析 YAML front-matter，并返回其后的正文

        Args:
            content: Markdown 文件内容

        Returns:
            (元数据字典或 None, 正文)。解析失败时正文退化为原始内容。
        """
        # 匹配 YAML front-matter: 以 --- 开头和结尾
        pattern = r'^---\s*\n(.*?)\n---\s*\n'
        match = re.match(pattern, content, re.DOTALL)

        if not match:
            return None, content

        body = content[match.end():].strip()
        try:
            return yaml.safe_load(match.group(1)), body
        except yaml.YAMLError as e:
            logger.warning(f"YAML 解析错误: {e}")
            return None, body

    def _scan_directory(
        self, skill_dir: Path, subdir: str, extensions: Optional[set[str]] = None
    ) -> list[str]:
        """递归扫描子目录中的文件

        Args:
            skill_dir: 技能目录
            subdir: 子目录名称 (如 "references", "scripts", "assets")
            extensions: 允许的扩展名，None 表示用全量白名单

        Returns:
            相对技能目录的 POSIX 路径列表，如 ["references/citation_styles.md"]
        """
        target_dir = skill_dir / subdir
        if not target_dir.is_dir():
            return []

        allowed = extensions or ALLOWED_EXTENSIONS
        files = []
        for f in target_dir.rglob("*"):
            if f.is_file() and f.suffix.lower() in allowed:
                files.append(f.relative_to(skill_dir).as_posix())

        return sorted(files)

    def _parse_skill(self, skill_dir: Path) -> Optional[Skill]:
        """解析单个技能目录

        Args:
            skill_dir: 技能目录路径

        Returns:
            Skill 对象，解析失败返回 None
        """
        skill_file = skill_dir / "SKILL.md"

        if not skill_file.exists():
            logger.warning(f"SKILL.md 不存在: {skill_dir}")
            return None

        try:
            content = skill_file.read_text(encoding="utf-8")
        except Exception as e:
            logger.warning(f"读取 SKILL.md 失败: {skill_dir}, 错误: {e}")
            return None

        # 解析 YAML front-matter（正文单独留下，供 load_skill 使用）
        metadata, body = self._parse_yaml_frontmatter(content)

        if metadata is None:
            logger.warning(f"解析 YAML front-matter 失败: {skill_file}")
            return None

        # 提取必需字段
        name = metadata.get("name")
        description = metadata.get("description")

        if not name:
            # 使用目录名作为后备
            name = skill_dir.name
            logger.info(f"使用目录名作为技能名称: {name}")

        if not description:
            # 尝试从内容中提取第一段作为描述
            for line in body.split("\n"):
                line = line.strip()
                if line and not line.startswith("#") and not line.startswith("---"):
                    description = line[:500]  # 截断过长的描述
                    break
            if not description:
                description = f"Skill: {name}"
            logger.info(f"使用提取的描述: {name}")

        # 提取可选字段，使用降级默认值
        allowed_tools = metadata.get("allowed-tools", [])
        if isinstance(allowed_tools, str):
            # 处理字符串格式 "[Read, Write, Edit]"
            allowed_tools = [t.strip() for t in allowed_tools.strip("[]").split(",") if t.strip()]

        license_text = metadata.get("license", "Unknown")
        # 清理 license 格式
        if license_text.lower().endswith(" license"):
            license_text = license_text[:-8]  # 移除 " license" 后缀

        # 从 metadata 嵌套对象中提取 author
        author = "Unknown"
        if "metadata" in metadata and isinstance(metadata["metadata"], dict):
            author = metadata["metadata"].get("skill-author", "Unknown")

        version = metadata.get("version")

        return Skill(
            name=name,
            description=description,
            allowedTools=allowed_tools,
            license=license_text,
            author=author,
            version=version,
            references=self._scan_directory(skill_dir, "references", _RESOURCE_DIRS["references"]),
            scripts=self._scan_directory(skill_dir, "scripts", _RESOURCE_DIRS["scripts"]),
            assets=self._scan_directory(skill_dir, "assets", _RESOURCE_DIRS["assets"]),
            enabled=True,
            path=skill_dir,
            body=body,
        )

    def _load_skills(self, force: bool = False) -> None:
        """加载所有技能

        Args:
            force: 是否强制重新加载
        """
        if self._loaded and not force:
            return

        self._cache.clear()

        if not self.skills_dir.exists():
            logger.warning(f"技能目录不存在: {self.skills_dir}")
            self._loaded = True
            return

        for item in self.skills_dir.iterdir():
            if not item.is_dir():
                continue

            # 跳过隐藏目录
            if item.name.startswith("."):
                continue

            skill = self._parse_skill(item)
            if skill:
                self._cache[skill.name] = skill
                logger.debug(f"加载技能: {skill.name}")

        self._loaded = True
        logger.info(f"共加载 {len(self._cache)} 个技能")

    def list_skills(self) -> list[Skill]:
        """获取所有技能列表

        Returns:
            技能列表
        """
        self._load_skills()
        return list(self._cache.values())

    def get_skill(self, name: str) -> Optional[Skill]:
        """根据名称获取技能

        Args:
            name: 技能名称

        Returns:
            Skill 对象，不存在返回 None
        """
        self._load_skills()
        return self._cache.get(name)

    def reload(self) -> None:
        """重新加载所有技能"""
        self._load_skills(force=True)

    # ==================== 内容读取（渐进式加载用） ====================

    def resource_list(self, name: str) -> list[str]:
        """技能包内所有可读资源的相对路径（references + scripts + assets）"""
        skill = self.get_skill(name)
        if not skill:
            return []
        return [*skill.references, *skill.scripts, *skill.assets]

    def read_resource(
        self, name: str, rel_path: str, offset: int = 0, limit: int = 30000
    ) -> tuple[str, bool]:
        """读取技能包内的一个文件

        Args:
            name: 技能名称
            rel_path: 相对技能目录的路径，如 "references/citation_styles.md"
            offset: 起始字符偏移（超长文件续读用）
            limit: 本次最多返回的字符数

        Returns:
            (内容片段, 是否还有剩余)

        Raises:
            SkillResourceError: 技能/文件不存在、路径越界、扩展名不允许
        """
        skill = self.get_skill(name)
        if not skill or not skill.path:
            raise SkillResourceError(f"技能不存在: {name}")

        if not rel_path or not rel_path.strip():
            raise SkillResourceError("path 不能为空")

        skill_root = skill.path.resolve()
        try:
            target = (skill_root / rel_path).resolve()
        except (OSError, ValueError) as e:
            raise SkillResourceError(f"非法路径: {rel_path} ({e})")

        # 路径穿越防护：必须落在技能目录内
        if not target.is_relative_to(skill_root):
            raise SkillResourceError(f"路径越界，只能读取技能包内的文件: {rel_path}")

        if target.suffix.lower() not in ALLOWED_EXTENSIONS:
            raise SkillResourceError(
                f"不支持的文件类型: {target.suffix or rel_path}（仅限文本文件）"
            )

        if not target.is_file():
            raise SkillResourceError(f"文件不存在: {rel_path}")

        try:
            content = target.read_text(encoding="utf-8", errors="replace")
        except Exception as e:
            raise SkillResourceError(f"读取失败: {rel_path} ({e})")

        offset = max(0, offset)
        chunk = content[offset:offset + max(1, limit)]
        truncated = len(content) > offset + len(chunk)
        return chunk, truncated

    def catalog(self, names: Optional[list[str]] = None) -> list[dict]:
        """技能目录（渐进式加载的第一级：只给名字和用途）

        Args:
            names: 限定范围；None = 全部技能

        Returns:
            [{name, description, references, scripts, assets}]
        """
        skills = self.list_skills()
        if names is not None:
            wanted = set(names)
            skills = [s for s in skills if s.name in wanted]
        return [
            {
                "name": s.name,
                "description": s.description,
                "references": s.references,
                "scripts": s.scripts,
                "assets": s.assets,
            }
            for s in skills
            if s.enabled
        ]


# 全局单例
_registry: Optional[SkillsRegistry] = None


def get_skills_registry() -> SkillsRegistry:
    """获取技能注册表单例"""
    global _registry
    if _registry is None:
        _registry = SkillsRegistry()
    return _registry
