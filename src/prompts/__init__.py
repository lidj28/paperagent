"""
PaperAgent 提示词模板库

这个模块提供了各Agent的专业化提示词模板。

使用方式：
```python
from src.prompts import (
    READER_SYSTEM_PROMPT_V2,
    ANALYST_SYSTEM_PROMPT_V2,
    CRITIC_SYSTEM_PROMPT_V2,
    EVALUATOR_SYSTEM_PROMPT_V2,
    get_system_prompt,
    get_paper_type_specific_prompt,
)

# 获取特定Agent的提示词
reader_prompt = get_system_prompt("reader", version="v2")

# 获取针对论文类型的补充提示
supplement = get_paper_type_specific_prompt("method", "analyst")
```
"""

from src.prompts.system_prompts_v2 import (
    # 类型定义
    PaperType,
    # 提示词常量
    READER_SYSTEM_PROMPT_V2,
    ANALYST_SYSTEM_PROMPT_V2,
    CRITIC_SYSTEM_PROMPT_V2,
    EVALUATOR_SYSTEM_PROMPT_V2,
    # 工具函数
    get_system_prompt,
    get_paper_type_specific_prompt,
)

__all__ = [
    # 类型
    "PaperType",
    # 提示词
    "READER_SYSTEM_PROMPT_V2",
    "ANALYST_SYSTEM_PROMPT_V2",
    "CRITIC_SYSTEM_PROMPT_V2",
    "EVALUATOR_SYSTEM_PROMPT_V2",
    # 函数
    "get_system_prompt",
    "get_paper_type_specific_prompt",
]
