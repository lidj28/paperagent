"""Prompt Library Service - 提示词模板库服务

管理全局提示词模板的 CRUD，包含内置模板的初始化。
"""

from datetime import datetime
from typing import Optional

from src.models.assistant import PromptTemplate, generate_template_id
from src.services.database import get_database


# ==================== 内置模板定义 ====================

BUILT_IN_TEMPLATES = [
    # Analysis
    {'id': 'tmpl_summarize', 'title': 'Summarize', 'content': 'Provide a comprehensive summary of this document, highlighting the main points and conclusions.', 'category': 'Analysis', 'icon': 'summarize'},
    {'id': 'tmpl_key_findings', 'title': 'Key Findings', 'content': 'What are the key findings and results presented in this paper?', 'category': 'Analysis', 'icon': 'lightbulb'},
    {'id': 'tmpl_methodology', 'title': 'Methodology', 'content': 'Explain the methodology used in this paper in detail.', 'category': 'Analysis', 'icon': 'science'},
    {'id': 'tmpl_contributions', 'title': 'Contributions', 'content': 'What are the main contributions of this paper to the field?', 'category': 'Analysis', 'icon': 'stars'},
    {'id': 'tmpl_limitations', 'title': 'Limitations', 'content': 'What are the limitations and potential weaknesses mentioned or implied in this paper?', 'category': 'Analysis', 'icon': 'warning'},

    # Review
    {'id': 'tmpl_strengths', 'title': 'Strengths', 'content': 'Identify the strengths of this paper, including its novelty, rigor, and significance.', 'category': 'Review', 'icon': 'thumb_up'},
    {'id': 'tmpl_weaknesses', 'title': 'Weaknesses', 'content': 'Identify potential weaknesses, gaps, or areas for improvement in this paper.', 'category': 'Review', 'icon': 'thumb_down'},
    {'id': 'tmpl_peer_review', 'title': 'Peer Review', 'content': 'Write a brief peer review of this paper, covering strengths, weaknesses, significance, and suggestions for improvement.', 'category': 'Review', 'icon': 'rate_review'},

    # Understanding
    {'id': 'tmpl_explain_simple', 'title': 'Explain Simply', 'content': 'Explain the main ideas of this paper in simple terms that a non-expert could understand.', 'category': 'Understanding', 'icon': 'school'},
    {'id': 'tmpl_related_work', 'title': 'Related Work', 'content': 'Summarize the related work and how this paper positions itself within the existing literature.', 'category': 'Understanding', 'icon': 'menu_book'},
    {'id': 'tmpl_key_terms', 'title': 'Key Terms', 'content': 'List and define the key technical terms and concepts used in this paper.', 'category': 'Understanding', 'icon': 'dictionary'},

    # Extraction
    {'id': 'tmpl_extract_data', 'title': 'Extract Data', 'content': 'Extract the main numerical results, statistics, and data points from this paper in a structured format.', 'category': 'Extraction', 'icon': 'table_chart'},
    {'id': 'tmpl_extract_refs', 'title': 'Key References', 'content': 'List the most important references cited in this paper and briefly explain why they are significant.', 'category': 'Extraction', 'icon': 'link'},
    {'id': 'tmpl_extract_equations', 'title': 'Key Equations', 'content': 'Identify and explain the most important equations and formulas in this paper.', 'category': 'Extraction', 'icon': 'functions'},
]


class PromptLibraryService:
    """提示词模板库服务"""

    def __init__(self):
        self.db = get_database()
        self._seed_built_in_templates()

    def _seed_built_in_templates(self):
        """初始化内置模板（仅在不存在时创建）"""
        existing = self.db.get_prompt_templates()
        existing_ids = {t['id'] for t in existing}

        for i, tmpl in enumerate(BUILT_IN_TEMPLATES):
            if tmpl['id'] not in existing_ids:
                data = {
                    **tmpl,
                    'isBuiltIn': True,
                    'sortOrder': i,
                    'createdAt': datetime.now().isoformat(),
                }
                self.db.add_prompt_template(data)

    def create_template(self, data: dict) -> Optional[dict]:
        """创建自定义模板"""
        template_id = generate_template_id()
        now = datetime.now().isoformat()

        template_data = {
            'id': template_id,
            'title': data['title'],
            'content': data['content'],
            'category': data.get('category', 'Custom'),
            'icon': data.get('icon', 'edit_note'),
            'isBuiltIn': False,
            'sortOrder': data.get('sortOrder', 0),
            'createdAt': now,
        }

        if self.db.add_prompt_template(template_data):
            return self.db.get_prompt_template(template_id)
        return None

    def get_template(self, template_id: str) -> Optional[dict]:
        """获取模板"""
        return self.db.get_prompt_template(template_id)

    def list_templates(self, category: Optional[str] = None) -> list[dict]:
        """获取模板列表"""
        return self.db.get_prompt_templates(category)

    def update_template(self, template_id: str, updates: dict) -> Optional[dict]:
        """更新模板（不允许更新内置模板的核心字段）"""
        template = self.db.get_prompt_template(template_id)
        if not template:
            return None

        # 内置模板只允许更新 sortOrder
        if template.get('isBuiltIn'):
            allowed = {k: v for k, v in updates.items() if k == 'sortOrder'}
            if not allowed:
                return template
            updates = allowed

        if self.db.update_prompt_template(template_id, updates):
            return self.db.get_prompt_template(template_id)
        return None

    def delete_template(self, template_id: str) -> bool:
        """删除模板（不允许删除内置模板）"""
        template = self.db.get_prompt_template(template_id)
        if not template:
            return False
        if template.get('isBuiltIn'):
            return False
        return self.db.delete_prompt_template(template_id)

    def search_templates(self, query: str) -> list[dict]:
        """搜索模板（按标题和内容）"""
        q = query.lower().strip()
        if not q:
            return self.list_templates()

        all_templates = self.list_templates()
        return [
            t for t in all_templates
            if q in t['title'].lower()
            or q in t['content'].lower()
            or q in t['category'].lower()
        ]


# 全局实例
_prompt_library_service: Optional[PromptLibraryService] = None


def get_prompt_library_service() -> PromptLibraryService:
    """获取全局提示词模板库服务"""
    global _prompt_library_service
    if _prompt_library_service is None:
        _prompt_library_service = PromptLibraryService()
    return _prompt_library_service
