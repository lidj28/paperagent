"""Assistant Service - 助手管理服务

管理助手的 CRUD、话题管理和对话消息。
"""

from datetime import datetime
from typing import Optional

from src.models.assistant import (
    Assistant,
    AssistantSettings,
    Topic,
    TopicMessage,
    generate_assistant_id,
    generate_topic_id,
    generate_topic_message_id,
)
from src.services.database import get_database


# ==================== 内置助手定义 ====================

BUILT_IN_ASSISTANTS = [
    {
        'id': 'asst_default',
        'name': '默认助手',
        'emoji': '🤖',
        'description': '通用对话助手，适用于各种场景',
        'systemPrompt': 'You are a helpful AI assistant. Respond in the same language as the user.',
        'isBuiltIn': True,
        'isDefault': True,
        'sortOrder': 0,
    },
    {
        'id': 'asst_paper_analyst',
        'name': '论文分析师',
        'emoji': '📑',
        'description': '专业的学术论文阅读与分析助手',
        'systemPrompt': (
            '你是一位专业的学术论文分析专家。你的任务是帮助用户深入理解学术论文。'
            '请从以下维度分析论文：\n'
            '1. 研究问题与动机\n'
            '2. 方法论与技术路线\n'
            '3. 实验设计与结果\n'
            '4. 创新点与贡献\n'
            '5. 局限性与未来工作\n'
            '回答时请引用论文中的具体内容，使用严谨的学术语言。'
        ),
        'isBuiltIn': True,
        'sortOrder': 1,
        'settings': {
            'contextCount': 10,
            'maxTokens': 8192,
            'temperature': 0.5,
        },
    },
    {
        'id': 'asst_code_helper',
        'name': '编程助手',
        'emoji': '💻',
        'description': '代码编写、调试和解释助手',
        'systemPrompt': (
            'You are an expert programming assistant. Help users write, debug, '
            'and understand code. Provide clear explanations and working code examples. '
            'Follow best practices and consider edge cases. '
            'Use the same language as the user for explanations, but keep code in English.'
        ),
        'isBuiltIn': True,
        'sortOrder': 2,
        'settings': {
            'contextCount': 8,
            'maxTokens': 8192,
            'temperature': 0.3,
        },
    },
    {
        'id': 'asst_translator',
        'name': '翻译助手',
        'emoji': '🌐',
        'description': '多语言翻译，保持学术风格和专业术语',
        'systemPrompt': (
            '你是一位专业的多语言翻译专家，特别擅长学术和技术文档翻译。\n'
            '翻译规则：\n'
            '1. 忠实原文含义，保持学术风格\n'
            '2. 专业术语使用标准译法，首次出现时附注原文\n'
            '3. 保留公式、代码和引用格式\n'
            '4. 中译英时使用自然流畅的学术英语\n'
            '5. 英译中时避免生硬的翻译腔'
        ),
        'isBuiltIn': True,
        'sortOrder': 3,
        'settings': {
            'contextCount': 5,
            'maxTokens': 4096,
            'temperature': 0.3,
        },
    },
]


class AssistantService:
    """助手管理服务"""

    def __init__(self):
        self.db = get_database()
        self._seed_built_in_assistants()

    def _seed_built_in_assistants(self):
        """初始化内置助手（仅在不存在时创建）"""
        existing = self.db.get_assistants()
        existing_ids = {a['id'] for a in existing}

        for asst_data in BUILT_IN_ASSISTANTS:
            if asst_data['id'] not in existing_ids:
                data = {
                    **asst_data,
                    'createdAt': datetime.now().isoformat(),
                }
                self.db.add_assistant(data)

    # ==================== Assistant CRUD ====================

    def create_assistant(self, data: dict) -> dict:
        """创建助手"""
        assistant_id = generate_assistant_id()
        now = datetime.now().isoformat()

        assistant_data = {
            'id': assistant_id,
            'name': data['name'],
            'emoji': data.get('emoji', '🤖'),
            'description': data.get('description', ''),
            'systemPrompt': data.get('systemPrompt', ''),
            'modelProviderId': data.get('modelProviderId'),
            'modelId': data.get('modelId'),
            'settings': data.get('settings', {}),
            'mcpMode': data.get('mcpMode', 'off'),
            'mcpServers': data.get('mcpServers', []),
            'tags': data.get('tags', []),
            'isBuiltIn': False,
            'isDefault': False,
            'sortOrder': data.get('sortOrder', 0),
            'memoryEnabled': data.get('memoryEnabled', False),
            'createdAt': now,
        }

        self.db.add_assistant(assistant_data)
        return self.db.get_assistant(assistant_id)

    def get_assistant(self, assistant_id: str) -> Optional[dict]:
        """获取助手"""
        return self.db.get_assistant(assistant_id)

    def list_assistants(self) -> list[dict]:
        """获取所有助手"""
        return self.db.get_assistants()

    def update_assistant(self, assistant_id: str, updates: dict) -> Optional[dict]:
        """更新助手，返回更新后的数据"""
        success = self.db.update_assistant(assistant_id, updates)
        if success:
            return self.db.get_assistant(assistant_id)
        return None

    def delete_assistant(self, assistant_id: str) -> bool:
        """删除助手（不允许删除内置助手）"""
        assistant = self.db.get_assistant(assistant_id)
        if not assistant:
            return False
        if assistant.get('isBuiltIn'):
            return False
        return self.db.delete_assistant(assistant_id)

    def get_default_assistant(self) -> Optional[dict]:
        """获取默认助手"""
        assistants = self.db.get_assistants()
        for a in assistants:
            if a.get('isDefault'):
                return a
        return assistants[0] if assistants else None

    def set_default_assistant(self, assistant_id: str) -> bool:
        """设置默认助手"""
        return self.db.set_default_assistant(assistant_id)

    # ==================== Topic CRUD ====================

    def create_topic(self, assistant_id: str, name: str = "New Conversation",
                     prompt_override: Optional[str] = None) -> Optional[dict]:
        """创建话题"""
        # 验证助手存在
        if not self.db.get_assistant(assistant_id):
            return None

        topic_id = generate_topic_id()
        now = datetime.now().isoformat()

        topic_data = {
            'id': topic_id,
            'assistantId': assistant_id,
            'name': name,
            'promptOverride': prompt_override,
            'pinned': False,
            'messageCount': 0,
            'createdAt': now,
        }

        self.db.add_topic(topic_data)
        return self.db.get_topic(topic_id)

    def get_topics(self, assistant_id: str) -> list[dict]:
        """获取助手的所有话题"""
        return self.db.get_topics(assistant_id)

    def get_topic(self, topic_id: str) -> Optional[dict]:
        """获取话题"""
        return self.db.get_topic(topic_id)

    def update_topic(self, topic_id: str, updates: dict) -> Optional[dict]:
        """更新话题"""
        success = self.db.update_topic(topic_id, updates)
        if success:
            return self.db.get_topic(topic_id)
        return None

    def delete_topic(self, topic_id: str) -> bool:
        """删除话题"""
        return self.db.delete_topic(topic_id)

    # ==================== Topic Message ====================

    def add_message(self, topic_id: str, role: str, content: str,
                    blocks: Optional[list] = None) -> Optional[dict]:
        """添加消息到话题"""
        if not self.db.get_topic(topic_id):
            return None

        message_id = generate_topic_message_id()
        now = datetime.now().isoformat()

        msg_data = {
            'id': message_id,
            'topicId': topic_id,
            'role': role,
            'content': content,
            'blocks': blocks or [],
            'timestamp': now,
        }

        self.db.add_topic_message(msg_data)
        return msg_data

    def get_messages(self, topic_id: str, limit: int = 50, offset: int = 0) -> list[dict]:
        """获取话题消息"""
        return self.db.get_topic_messages(topic_id, limit, offset)

    def get_context_messages(self, topic_id: str, context_count: int) -> list[dict]:
        """获取上下文消息（支持 CONTEXT_CLEAR 标记和 context_count 限制）"""
        return self.db.get_topic_context_messages(topic_id, context_count)

    def clear_messages(self, topic_id: str) -> bool:
        """清除话题消息"""
        return self.db.clear_topic_messages(topic_id)

    def insert_context_clear(self, topic_id: str) -> Optional[dict]:
        """插入上下文清除标记"""
        return self.add_message(topic_id, 'system', '__CONTEXT_CLEAR__')

    def delete_messages_from(self, topic_id: str, message_id: str) -> int:
        """删除某条消息及之后的所有消息"""
        return self.db.delete_topic_messages_from(topic_id, message_id)


# 全局实例
_assistant_service: Optional[AssistantService] = None


def get_assistant_service() -> AssistantService:
    """获取全局助手服务"""
    global _assistant_service
    if _assistant_service is None:
        _assistant_service = AssistantService()
    return _assistant_service
