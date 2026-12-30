"""User Memory Service - 跨会话记忆服务

提供跨会话的用户偏好和事实记忆管理，
包括 LLM 驱动的自动事实提取和记忆更新。
"""

import json
import logging
from datetime import datetime
from typing import Optional

from src.models.assistant import generate_memory_id
from src.services.database import get_database

logger = logging.getLogger(__name__)


# ==================== Prompt 模板 ====================

# 详细的记忆分类定义
MEMORY_CATEGORIES = {
    # === 回复偏好 ===
    'response_style': {
        'label': '回复风格',
        'description': 'How the user prefers responses to be structured',
        'examples': ['简洁回答', '详细解释', '直接给结论', '先概述再展开']
    },
    'output_format': {
        'label': '输出格式',
        'description': 'Preferred output formats',
        'examples': ['使用代码块', '表格呈现数据', '使用列表', 'Markdown格式', '包含示例']
    },
    'language': {
        'label': '语言偏好',
        'description': 'Language and terminology preferences',
        'examples': ['使用中文', '使用英文', '避免专业术语', '使用专业术语', '双语对照']
    },
    'communication': {
        'label': '沟通方式',
        'description': 'How user prefers to interact',
        'examples': ['一步步引导', '直接给答案', '多提问确认', '主动建议', '解释原因']
    },

    # === 用户背景 ===
    'expertise': {
        'label': '专业领域',
        'description': "User's expertise and technical background",
        'examples': ['Python开发者', '机器学习研究', '前端工程师', '数据分析师', '产品经理']
    },
    'tools': {
        'label': '工具环境',
        'description': 'Tools and environment user works with',
        'examples': ['使用VS Code', '使用PyCharm', 'Mac环境', 'Windows环境', '使用Docker']
    },
    'context': {
        'label': '用户上下文',
        'description': 'Current project or role context',
        'examples': ['正在开发XX项目', '学习XX技术', '准备面试', '写论文中', '创业项目']
    },
    'workflow': {
        'label': '工作习惯',
        'description': "User's workflow preferences",
        'examples': ['喜欢TDD', '先设计后实现', '迭代开发', '文档优先', '代码审查']
    },

    # === 行为指令 ===
    'do': {
        'label': '要求做',
        'description': 'Things user wants the assistant to do',
        'examples': ['总是检查代码错误', '提供多个方案', '引用来源', '考虑边界情况', '添加注释']
    },
    'avoid': {
        'label': '要求避免',
        'description': 'Things user wants the assistant to avoid',
        'examples': ['不要过度解释', '不用表情符号', '避免假设', '不要重复问题', '不用道歉']
    },
}

FACT_EXTRACTION_PROMPT = """Analyze the following conversation and extract key facts about the user that should be remembered for future conversations.

## Memory Categories (use these exact category names):

### Response Preferences
- **response_style**: How user prefers responses (concise vs detailed, direct vs exploratory)
- **output_format**: Preferred formats (code blocks, tables, lists, examples, markdown)
- **language**: Language preferences (Chinese, English, technical terms, bilingual)
- **communication**: Interaction style (step-by-step, direct answers, ask questions, proactive suggestions)

### User Background
- **expertise**: User's expertise and technical background (programming languages, fields, experience level)
- **tools**: Tools and environment (IDE, OS, frameworks, databases)
- **context**: Current project or role context (what they're working on, goals)
- **workflow**: Work habits and methodologies (TDD, agile, documentation practices)

### Behavioral Instructions
- **do**: Things user explicitly wants the assistant to do in future conversations
- **avoid**: Things user explicitly wants the assistant to NOT do

## Guidelines:
1. Only extract information that is CLEARLY stated or STRONGLY implied
2. Be specific and actionable (not vague generalizations)
3. Prefer user's explicit statements over inferences
4. Each fact should be a complete, standalone statement
5. Focus on information that will be useful in FUTURE conversations

Output JSON format:
{{"facts": [{{"category": "category_name", "content": "specific fact about the user"}}]}}

Conversation:
{conversation}

Extract the facts (JSON only, no markdown):"""

MEMORY_UPDATE_PROMPT = """You are a memory management system. Given existing memory facts and newly extracted facts, determine what actions to take.

Existing facts:
{existing_facts}

New facts:
{new_facts}

For each new fact, determine:
- **ADD**: This is new information not covered by existing facts
- **UPDATE**: This updates or refines an existing fact (provide the existing fact ID)
- **NONE**: This is already covered by an existing fact (duplicate)

Output JSON format:
{{"actions": [{{"action": "ADD|UPDATE|NONE", "existing_id": "id or null", "content": "fact content", "category": "category"}}]}}

Determine the actions (JSON only, no markdown):"""


class UserMemoryService:
    """跨会话记忆服务"""

    def __init__(self):
        self.db = get_database()

    # ==================== CRUD ====================

    def get_facts(self, assistant_id: Optional[str] = None) -> list[dict]:
        """获取记忆事实"""
        return self.db.get_memory_facts(assistant_id)

    def get_fact(self, fact_id: str) -> Optional[dict]:
        """获取单个记忆事实"""
        return self.db.get_memory_fact(fact_id)

    def add_fact(self, data: dict) -> Optional[dict]:
        """手动添加记忆事实"""
        fact_id = generate_memory_id()
        now = datetime.now().isoformat()

        fact_data = {
            'id': fact_id,
            'assistantId': data.get('assistantId'),
            'category': data.get('category', 'preference'),
            'content': data['content'],
            'sourceTopicId': data.get('sourceTopicId'),
            'sourceMessageId': data.get('sourceMessageId'),
            'confidence': data.get('confidence', 1.0),
            'createdAt': now,
        }

        if self.db.add_memory_fact(fact_data):
            return self.db.get_memory_fact(fact_id)
        return None

    def update_fact(self, fact_id: str, updates: dict) -> Optional[dict]:
        """更新记忆事实"""
        if self.db.update_memory_fact(fact_id, updates):
            return self.db.get_memory_fact(fact_id)
        return None

    def delete_fact(self, fact_id: str) -> bool:
        """删除记忆事实"""
        return self.db.delete_memory_fact(fact_id)

    def clear_facts(self, assistant_id: Optional[str] = None) -> int:
        """清除记忆事实"""
        return self.db.clear_memory_facts(assistant_id)

    # ==================== 记忆上下文 ====================

    def get_memory_context(self, assistant_id: Optional[str] = None) -> str:
        """将记忆事实格式化为系统提示词注入文本"""
        facts = self.db.get_memory_facts(assistant_id)
        if assistant_id:
            facts.extend(self.db.get_memory_facts())
        if not facts:
            return ""

        # 按类别分组，使用 MEMORY_CATEGORIES 定义
        grouped: dict[str, list[str]] = {}

        for fact in facts:
            if fact.get('confidence', 1.0) < 0.5:
                continue  # 跳过低置信度事实
            cat = fact.get('category', 'response_style')
            # 获取类别标签
            cat_info = MEMORY_CATEGORIES.get(cat)
            label = cat_info['label'] if cat_info else cat
            if label not in grouped:
                grouped[label] = []
            grouped[label].append(fact['content'])

        if not grouped:
            return ""

        lines = ["### User Memory (Learned Preferences)"]
        lines.append("Apply these learned preferences to all responses:\n")
        for label, items in grouped.items():
            lines.append(f"**{label}:**")
            for item in items:
                lines.append(f"- {item}")
        lines.append("")

        return "\n".join(lines)

    # ==================== LLM 驱动的记忆提取 ====================

    async def extract_facts(self, messages: list[dict]) -> list[dict]:
        """从对话消息中提取事实

        Args:
            messages: 对话消息列表 [{"role": "user/assistant", "content": "..."}]

        Returns:
            提取的事实列表 [{"category": "...", "content": "..."}]
        """
        if not messages or len(messages) < 4:
            return []  # 至少需要 2 轮对话

        # 格式化对话
        conversation_text = ""
        for msg in messages:
            role = "User" if msg.get('role') == 'user' else "Assistant"
            content = msg.get('content', '')[:500]  # 截断过长消息
            conversation_text += f"{role}: {content}\n"

        prompt = FACT_EXTRACTION_PROMPT.format(conversation=conversation_text)

        try:
            from src.services.llm import get_llm_service, ModelTier
            llm = get_llm_service()
            response = await llm.generate(
                prompt=prompt,
                system_prompt="You are a fact extraction system. Output valid JSON only.",
                tier=ModelTier.HAIKU,
                max_tokens=1024,
                temperature=0.1,
            )

            # 解析 JSON 响应
            response = response.strip()
            if response.startswith("```"):
                response = response.split("\n", 1)[1].rsplit("```", 1)[0].strip()

            result = json.loads(response)
            return result.get('facts', [])
        except Exception as e:
            logger.warning(f"Failed to extract facts: {e}")
            return []

    async def update_memory(self, assistant_id: Optional[str], new_facts: list[dict],
                            source_topic_id: Optional[str] = None) -> dict:
        """将新提取的事实与现有记忆对比并更新

        Returns:
            {"added": int, "updated": int, "skipped": int}
        """
        if not new_facts:
            return {"added": 0, "updated": 0, "skipped": 0}

        existing_facts = self.db.get_memory_facts(assistant_id)
        owned_ids = {fact["id"] for fact in existing_facts}

        # 如果没有现有记忆，直接添加所有新事实
        if not existing_facts:
            added = 0
            for fact in new_facts:
                result = self.add_fact({
                    'assistantId': assistant_id,
                    'category': fact.get('category', 'preference'),
                    'content': fact['content'],
                    'sourceTopicId': source_topic_id,
                    'confidence': 0.8,
                })
                if result:
                    added += 1
            return {"added": added, "updated": 0, "skipped": 0}

        # 使用 LLM 对比现有记忆和新事实
        existing_text = json.dumps([
            {"id": f['id'], "category": f['category'], "content": f['content']}
            for f in existing_facts
        ], ensure_ascii=False)
        new_text = json.dumps(new_facts, ensure_ascii=False)

        prompt = MEMORY_UPDATE_PROMPT.format(
            existing_facts=existing_text,
            new_facts=new_text,
        )

        try:
            from src.services.llm import get_llm_service, ModelTier
            llm = get_llm_service()
            response = await llm.generate(
                prompt=prompt,
                system_prompt="You are a memory management system. Output valid JSON only.",
                tier=ModelTier.HAIKU,
                max_tokens=1024,
                temperature=0.1,
            )

            response = response.strip()
            if response.startswith("```"):
                response = response.split("\n", 1)[1].rsplit("```", 1)[0].strip()

            result = json.loads(response)
            actions = result.get('actions', [])

            stats = {"added": 0, "updated": 0, "skipped": 0}
            for action in actions:
                act = action.get('action', 'NONE')
                if act == 'ADD':
                    self.add_fact({
                        'assistantId': assistant_id,
                        'category': action.get('category', 'preference'),
                        'content': action['content'],
                        'sourceTopicId': source_topic_id,
                        'confidence': 0.8,
                    })
                    stats['added'] += 1
                elif act == 'UPDATE' and action.get('existing_id') in owned_ids:
                    changes = {'content': action['content']}
                    if action.get('category'):
                        changes['category'] = action['category']
                    updated = self.update_fact(action['existing_id'], changes)
                    stats['updated' if updated else 'skipped'] += 1
                else:
                    stats['skipped'] += 1

            return stats
        except Exception as e:
            logger.warning(f"Failed to update memory: {e}")
            # 回退：直接添加所有新事实
            added = 0
            for fact in new_facts:
                result = self.add_fact({
                    'assistantId': assistant_id,
                    'category': fact.get('category', 'preference'),
                    'content': fact['content'],
                    'sourceTopicId': source_topic_id,
                    'confidence': 0.6,
                })
                if result:
                    added += 1
            return {"added": added, "updated": 0, "skipped": 0}


# 全局实例
_user_memory_service: Optional[UserMemoryService] = None


def get_user_memory_service() -> UserMemoryService:
    """获取全局用户记忆服务"""
    global _user_memory_service
    if _user_memory_service is None:
        _user_memory_service = UserMemoryService()
    return _user_memory_service
