"""
PaperAgent 提示词模板库

原来这里导出的是 Reader / Analyst / Critic / Evaluator 四份系统提示词
（system_prompts_v2.py）。那四个 agent 已随旧管线一起删除，单篇深读改由
src.services.analysis 的自主 harness 负责，它的提示词在
src/prompts/../services/analysis/prompts.py，按运行时上下文拼装，不走这里。

现在本包只剩论文精讲（lecture）用的模板：

```python
from src.prompts.lecture_prompts import LECTURE_SYSTEM_PROMPT_V2
```
"""

from src.prompts.lecture_prompts import LECTURE_SYSTEM_PROMPT_V2

__all__ = [
    "LECTURE_SYSTEM_PROMPT_V2",
]
