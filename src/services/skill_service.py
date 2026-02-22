"""Skill Service — Skill 管理服务

提供 Skill 的 CRUD、内置 Skill 初始化和使用统计。
"""

import logging
from datetime import datetime
from typing import Optional

from src.models.skill import generate_skill_id
from src.services.database import get_database

logger = logging.getLogger(__name__)


# ==================== 内置 Skill 定义 ====================
# 对齐前端 SYSTEM_SKILLS (types/skill.ts)

BUILT_IN_SKILLS = [
    {
        'id': 'skill_default',
        'name': '默认助手',
        'description': '通用 AI 助手，可以帮助回答各种问题',
        'emoji': '🤖',
        'avatar': 'smart_toy',
        'systemPrompt': "You are a helpful AI assistant. Respond concisely and accurately in the user's language.",
        'promptVariables': [],
        'toolIds': [],
        'knowledgeBaseIds': [],
        'mcpServerIds': [],
        'mcpMode': 'off',
        'tags': ['default'],
        'isSystem': True,
        'enabled': True,
        'category': 'general',
        'sortOrder': 0,
        'webSearchEnabled': False,
        'streamEnabled': True,
        'showThinking': False,
        'includeDateTime': False,
        'includeSummary': False,
    },
    {
        'id': 'skill_paper_analyst',
        'name': '论文分析师',
        'description': '专业的学术论文分析和解读助手',
        'emoji': '🔬',
        'avatar': 'science',
        'systemPrompt': (
            "You are a professional academic paper analyst. When analyzing papers:\n"
            "1. Identify key contributions and novelty\n"
            "2. Evaluate methodology and experimental design\n"
            "3. Assess statistical validity and reproducibility\n"
            "4. Summarize findings with evidence citations\n"
            "5. Identify limitations and future directions\n"
            "Always cite specific sections, figures, or tables as evidence."
        ),
        'promptVariables': [
            {
                'name': 'focus',
                'label': '分析重点',
                'type': 'select',
                'options': ['方法论', '实验设计', '结果分析', '全面分析'],
                'default': '全面分析',
            },
        ],
        'toolIds': [],
        'knowledgeBaseIds': [],
        'mcpServerIds': [],
        'mcpMode': 'off',
        'tags': ['research', 'academic'],
        'isSystem': True,
        'enabled': True,
        'category': 'research',
        'sortOrder': 1,
        'webSearchEnabled': True,
        'streamEnabled': True,
        'showThinking': True,
        'includeDateTime': False,
        'includeSummary': False,
    },
    {
        'id': 'skill_code_helper',
        'name': '代码助手',
        'description': '编程和代码分析助手',
        'emoji': '💻',
        'avatar': 'code',
        'systemPrompt': (
            "You are an expert programmer. When writing or reviewing code:\n"
            "- Write clean, well-documented code\n"
            "- Explain your approach before coding\n"
            "- Use best practices and common patterns\n"
            "- Consider edge cases and error handling\n"
            "- Provide tests when appropriate"
        ),
        'promptVariables': [
            {
                'name': 'language',
                'label': '编程语言',
                'type': 'select',
                'options': ['Python', 'JavaScript', 'TypeScript', 'Java', 'Go', 'Rust', 'C++', 'Other'],
                'default': 'Python',
            },
        ],
        'toolIds': [],
        'knowledgeBaseIds': [],
        'mcpServerIds': [],
        'mcpMode': 'off',
        'tags': ['coding', 'development'],
        'isSystem': True,
        'enabled': True,
        'category': 'coding',
        'sortOrder': 2,
        'webSearchEnabled': False,
        'streamEnabled': True,
        'showThinking': False,
        'includeDateTime': False,
        'includeSummary': False,
    },
    {
        'id': 'skill_translator',
        'name': '翻译官',
        'description': '中英文学术翻译，保持专业术语准确',
        'emoji': '🌐',
        'avatar': 'translate',
        'systemPrompt': (
            "You are a professional academic translator specializing in Chinese-English translation.\n"
            "- Maintain academic tone and terminology accuracy\n"
            "- Preserve the original meaning and nuance\n"
            "- Use field-specific terminology consistently\n"
            "- For ambiguous terms, provide the original in parentheses\n"
            "Translate to {{targetLanguage}}."
        ),
        'promptVariables': [
            {
                'name': 'targetLanguage',
                'label': '目标语言',
                'type': 'select',
                'options': ['Chinese', 'English'],
                'default': 'Chinese',
                'required': True,
            },
            {
                'name': 'field',
                'label': '专业领域',
                'type': 'select',
                'options': ['通用', '计算机科学', '医学', '法律', '商业', '文学'],
                'default': '通用',
            },
        ],
        'toolIds': [],
        'knowledgeBaseIds': [],
        'mcpServerIds': [],
        'mcpMode': 'off',
        'tags': ['translation', 'academic'],
        'isSystem': True,
        'enabled': True,
        'category': 'translation',
        'sortOrder': 3,
        'webSearchEnabled': False,
        'streamEnabled': True,
        'showThinking': False,
        'includeDateTime': False,
        'includeSummary': False,
    },
    {
        'id': 'skill_creative_writer',
        'name': '创意写作',
        'description': '创意写作和内容创作助手',
        'emoji': '🎨',
        'avatar': 'palette',
        'systemPrompt': (
            "You are a creative writing assistant. Help with:\n"
            "- Story ideation and development\n"
            "- Character creation\n"
            "- Plot structure\n"
            "- Writing style and voice\n"
            "- Editing and refinement\n"
            "Match the tone and style specified by the user."
        ),
        'promptVariables': [
            {
                'name': 'genre',
                'label': '体裁',
                'type': 'select',
                'options': ['小说', '散文', '诗歌', '剧本', '博客', '广告文案'],
                'default': '小说',
            },
            {
                'name': 'tone',
                'label': '语气',
                'type': 'select',
                'options': ['正式', '轻松', '幽默', '严肃', '诗意'],
                'default': '轻松',
            },
        ],
        'toolIds': [],
        'knowledgeBaseIds': [],
        'mcpServerIds': [],
        'mcpMode': 'off',
        'tags': ['writing', 'creative'],
        'isSystem': True,
        'enabled': True,
        'category': 'creative',
        'sortOrder': 4,
        'webSearchEnabled': False,
        'streamEnabled': True,
        'showThinking': False,
        'includeDateTime': False,
        'includeSummary': False,
    },
]


class SkillService:
    """Skill 管理服务"""

    def __init__(self):
        self.db = get_database()
        self._seed_built_in_skills()

    def _seed_built_in_skills(self):
        """初始化内置 Skill（仅在不存在时创建）"""
        existing = self.db.get_skills()
        existing_ids = {s['id'] for s in existing}

        for skill_data in BUILT_IN_SKILLS:
            if skill_data['id'] not in existing_ids:
                data = {
                    **skill_data,
                    'createdAt': datetime.now().isoformat(),
                }
                self.db.add_skill(data)
                logger.info(f"[SkillService] 内置 Skill 已创建: {skill_data['name']}")

    # ==================== CRUD ====================

    def create_skill(self, data: dict) -> Optional[dict]:
        """创建 Skill"""
        skill_id = generate_skill_id()
        now = datetime.now().isoformat()

        skill_data = {
            'id': skill_id,
            'name': data['name'],
            'description': data.get('description', ''),
            'emoji': data.get('emoji', '🤖'),
            'avatar': data.get('avatar'),
            'color': data.get('color'),
            'systemPrompt': data.get('system_prompt', data.get('systemPrompt', '')),
            'promptVariables': data.get('prompt_variables', data.get('promptVariables', [])),
            'hideContext': data.get('hide_context', data.get('hideContext', False)),
            'defaultModelId': data.get('default_model_id', data.get('defaultModelId')),
            'defaultProviderId': data.get('default_provider_id', data.get('defaultProviderId')),
            'temperature': data.get('temperature'),
            'maxTokens': data.get('max_tokens', data.get('maxTokens')),
            'topP': data.get('top_p', data.get('topP')),
            'frequencyPenalty': data.get('frequency_penalty', data.get('frequencyPenalty')),
            'presencePenalty': data.get('presence_penalty', data.get('presencePenalty')),
            'toolIds': data.get('tool_ids', data.get('toolIds', [])),
            'knowledgeBaseIds': data.get('knowledge_base_ids', data.get('knowledgeBaseIds', [])),
            'mcpServerIds': data.get('mcp_server_ids', data.get('mcpServerIds', [])),
            'mcpMode': data.get('mcp_mode', data.get('mcpMode', 'off')),
            'webSearchEnabled': data.get('web_search_enabled', data.get('webSearchEnabled', False)),
            'maxContextMessages': data.get('max_context_messages', data.get('maxContextMessages')),
            'contextStrategy': data.get('context_strategy', data.get('contextStrategy', 'none')),
            'includeDateTime': data.get('include_date_time', data.get('includeDateTime', False)),
            'includeSummary': data.get('include_summary', data.get('includeSummary', False)),
            'contextInstructions': data.get('context_instructions', data.get('contextInstructions')),
            'outputFormat': data.get('output_format', data.get('outputFormat')),
            'outputLanguage': data.get('output_language', data.get('outputLanguage')),
            'streamEnabled': data.get('stream_enabled', data.get('streamEnabled', True)),
            'showThinking': data.get('show_thinking', data.get('showThinking', False)),
            'isSystem': False,
            'enabled': data.get('enabled', True),
            'category': data.get('category', 'custom'),
            'tags': data.get('tags', []),
            'sortOrder': data.get('sort_order', data.get('sortOrder', 0)),
            'usageCount': 0,
            'lastUsedAt': None,
            'createdAt': now,
        }

        success = self.db.add_skill(skill_data)
        if not success:
            return None
        return self.db.get_skill(skill_id)

    def get_skill(self, skill_id: str) -> Optional[dict]:
        """获取单个 Skill"""
        return self.db.get_skill(skill_id)

    def list_skills(self) -> list[dict]:
        """获取所有 Skill"""
        return self.db.get_skills()

    def update_skill(self, skill_id: str, updates: dict) -> Optional[dict]:
        """更新 Skill"""
        existing = self.db.get_skill(skill_id)
        if not existing:
            return None

        # 兼容 snake_case 和 camelCase 输入
        normalized = {}
        snake_to_camel = {
            'system_prompt': 'systemPrompt',
            'prompt_variables': 'promptVariables',
            'hide_context': 'hideContext',
            'default_model_id': 'defaultModelId',
            'default_provider_id': 'defaultProviderId',
            'max_tokens': 'maxTokens',
            'top_p': 'topP',
            'frequency_penalty': 'frequencyPenalty',
            'presence_penalty': 'presencePenalty',
            'tool_ids': 'toolIds',
            'knowledge_base_ids': 'knowledgeBaseIds',
            'mcp_server_ids': 'mcpServerIds',
            'mcp_mode': 'mcpMode',
            'web_search_enabled': 'webSearchEnabled',
            'max_context_messages': 'maxContextMessages',
            'context_strategy': 'contextStrategy',
            'include_date_time': 'includeDateTime',
            'include_summary': 'includeSummary',
            'context_instructions': 'contextInstructions',
            'output_format': 'outputFormat',
            'output_language': 'outputLanguage',
            'stream_enabled': 'streamEnabled',
            'show_thinking': 'showThinking',
            'is_system': 'isSystem',
            'sort_order': 'sortOrder',
            'usage_count': 'usageCount',
            'last_used_at': 'lastUsedAt',
        }

        for key, value in updates.items():
            camel_key = snake_to_camel.get(key, key)
            normalized[camel_key] = value

        success = self.db.update_skill(skill_id, normalized)
        if not success:
            return None
        return self.db.get_skill(skill_id)

    def delete_skill(self, skill_id: str) -> bool:
        """删除 Skill"""
        return self.db.delete_skill(skill_id)

    def duplicate_skill(self, skill_id: str) -> Optional[dict]:
        """复制 Skill"""
        original = self.db.get_skill(skill_id)
        if not original:
            return None

        new_data = {**original}
        new_data['name'] = f"{original['name']} (副本)"
        new_data.pop('id', None)
        new_data.pop('createdAt', None)
        new_data.pop('updatedAt', None)
        new_data['isSystem'] = False
        new_data['usageCount'] = 0
        new_data['lastUsedAt'] = None

        return self.create_skill(new_data)

    def record_usage(self, skill_id: str) -> bool:
        """记录 Skill 使用"""
        return self.db.record_skill_usage(skill_id)

    # ==================== 导入/导出 ====================

    def export_skill(self, skill_id: str) -> Optional[dict]:
        """导出 Skill 为可分享的 JSON dict（去掉运行时字段）"""
        skill = self.db.get_skill(skill_id)
        if not skill:
            return None
        export_data = {**skill}
        # 去掉不可移植的字段
        for key in ['id', 'isSystem', 'usageCount', 'lastUsedAt',
                     'createdAt', 'updatedAt', 'enabled', 'sortOrder']:
            export_data.pop(key, None)
        export_data['_exportVersion'] = 1
        return export_data

    def import_skill(self, data: dict) -> Optional[dict]:
        """从导出的 JSON 创建新 Skill"""
        import_data = {**data}
        # 清理导出元数据和不可移植字段
        for key in ['_exportVersion', '_export_version', 'id',
                     'isSystem', 'is_system', 'usageCount', 'usage_count',
                     'lastUsedAt', 'last_used_at', 'createdAt', 'created_at',
                     'updatedAt', 'updated_at']:
            import_data.pop(key, None)
        import_data['isSystem'] = False
        return self.create_skill(import_data)


# ==================== 全局单例 ====================

_service: Optional[SkillService] = None


def get_skill_service() -> SkillService:
    """获取 Skill 服务单例"""
    global _service
    if _service is None:
        _service = SkillService()
    return _service
