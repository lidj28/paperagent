"""Skills Registry Service

扫描 .claude/skills/*/SKILL.md 文件，解析 YAML front-matter 元数据，
提供 list/get 接口供 API 层调用。

降级策略：
- 解析失败的文件会被跳过，不影响其他技能
- 缺失字段使用默认值：
  - allowedTools: [] (空列表)
  - license: "Unknown"
  - author: "Unknown"
  - version: None
  - references: [] (从 references/ 目录扫描)
  - scripts: [] (从 scripts/ 目录扫描)
  - enabled: True
"""
import logging
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

import yaml

logger = logging.getLogger(__name__)


@dataclass
class Skill:
    """技能元数据模型"""
    name: str
    description: str
    allowedTools: list[str] = field(default_factory=list)
    license: str = "Unknown"
    author: str = "Unknown"
    version: Optional[str] = None
    references: list[str] = field(default_factory=list)
    scripts: list[str] = field(default_factory=list)
    enabled: bool = True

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
            "enabled": self.enabled,
        }


class SkillsRegistry:
    """技能注册表服务

    扫描 .claude/skills/ 目录，解析 SKILL.md 文件中的元数据。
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

    def _parse_yaml_frontmatter(self, content: str) -> Optional[dict]:
        """解析 YAML front-matter

        Args:
            content: Markdown 文件内容

        Returns:
            解析后的 YAML 字典，解析失败返回 None
        """
        # 匹配 YAML front-matter: 以 --- 开头和结尾
        pattern = r'^---\s*\n(.*?)\n---\s*\n'
        match = re.match(pattern, content, re.DOTALL)

        if not match:
            return None

        try:
            yaml_content = match.group(1)
            return yaml.safe_load(yaml_content)
        except yaml.YAMLError as e:
            logger.warning(f"YAML 解析错误: {e}")
            return None

    def _scan_directory(self, skill_dir: Path, subdir: str, extension: str = ".md") -> list[str]:
        """扫描子目录中的文件

        Args:
            skill_dir: 技能目录
            subdir: 子目录名称 (如 "references", "scripts")
            extension: 文件扩展名

        Returns:
            文件名列表
        """
        target_dir = skill_dir / subdir
        if not target_dir.exists():
            return []

        files = []
        for f in target_dir.iterdir():
            if f.is_file() and f.suffix == extension:
                files.append(f.name)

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

        # 解析 YAML front-matter
        metadata = self._parse_yaml_frontmatter(content)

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
            lines = content.split("\n")
            for line in lines:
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

        # 扫描 references 和 scripts 目录
        references = self._scan_directory(skill_dir, "references", ".md")
        scripts = self._scan_directory(skill_dir, "scripts", ".py")

        return Skill(
            name=name,
            description=description,
            allowedTools=allowed_tools,
            license=license_text,
            author=author,
            version=version,
            references=references,
            scripts=scripts,
            enabled=True,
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


# 全局单例
_registry: Optional[SkillsRegistry] = None


def get_skills_registry() -> SkillsRegistry:
    """获取技能注册表单例"""
    global _registry
    if _registry is None:
        _registry = SkillsRegistry()
    return _registry
