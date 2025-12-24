# PaperAgent 开发规范

## 项目定位

多Agent协作的AI论文追踪与分析系统。

---

## 架构文档

- **当前架构**：[docs/architecture/multi-agent-design.md](docs/architecture/multi-agent-design.md)
- **v2.0架构**：[docs/architecture/multi-agent-design-v2.md](docs/architecture/multi-agent-design-v2.md)（重构目标）

---

## 核心工作流

### 1. 单篇论文分析

```
Crawler → PDFProcessor → Reader → Analyst → Critic → Evaluator
                                                          │
                                                          ▼
                                               Reporter → Publisher
```

**触发**：`python -m src.main analyze <paper_id>`

### 2. 每日论文追踪

```
08:00 定时触发
        │
        ▼
    Crawler.fetch_latest(sources=all, limit=50)
        │
        ▼
    Reader.quick_scan() → 过滤高相关论文
        │
        ▼
    Analyst.analyze_batch() [并行]
        │
        ▼
    Synthesizer.daily_summary()
        │
        ▼
    Reporter.generate(template="daily_digest")
        │
        ▼
    Publisher.publish(channels=["file", "notification"])
```

**触发**：`python -m src.main daily` 或定时任务

### 3. 深度研究

```
用户查询 → Crawler.search()
              │
              ▼
        PDFProcessor.batch_process() [并行]
              │
              ▼
        Reader.deep_read_batch()
              │
              ▼
        Analyst.comparative_analysis()
              │
              ▼
        [Discussion: Analyst + Critic + Synthesizer]
              │
              ▼
        Reporter.generate(template="research_report")
```

**触发**：`python -m src.main research "<query>"`

---

## 质量门控

| 门控点 | 位置 | 检查项 | 不通过处理 |
|--------|------|--------|------------|
| G1 数据质量 | Crawler后 | 完整性、去重 | 过滤 |
| G2 分析质量 | Analyst后 | confidence >= 0.7 | 触发Critic |
| G3 报告质量 | Reporter后 | 格式、完整性 | 重新生成 |
| G4 发布审批 | Publisher前 | 重要报告 | 等待确认 |

---

## Agent开发指南

### 创建新Agent

```python
from src.agents.base import Agent, AgentRole, AgentConfig
from src.models.message import Task

class MyAgent(Agent):
    def __init__(self):
        super().__init__(
            agent_id="my_agent",
            role=AgentRole.ANALYST,  # 选择合适的角色
            config=AgentConfig(model="claude-sonnet-4-20250514"),
        )

    @property
    def system_prompt(self) -> str:
        return """你是...的专家Agent。"""

    async def process_task(self, task: Task) -> dict:
        # 1. 获取记忆上下文
        context = self.get_memory_context(task.input_data)

        # 2. 执行任务逻辑
        result = await self._do_work(task.input_data)

        # 3. 返回结果（必须包含confidence）
        return {
            "result": result,
            "confidence": 0.85,
            "needs_review": False,
        }
```

### 添加数据源

```python
from src.agents.crawlers.base_crawler import BaseCrawler

class NewSourceCrawler(BaseCrawler):
    @property
    def source_name(self) -> str:
        return "new_source"

    async def fetch_latest(self, max_results: int = 100) -> list[Paper]:
        # 实现获取最新论文逻辑
        pass

    async def search(self, query: str, max_results: int = 50) -> list[Paper]:
        # 实现搜索逻辑
        pass
```

---

## 代码规范

### 提交前检查

```bash
ruff check src/          # Linting
mypy src/                # 类型检查
pytest tests/ -v         # 单元测试
```

### Git提交格式

```
feat(agent): 添加新的XXAgent
fix(crawler): 修复arXiv解析错误
refactor(workflow): 简化分析流程
```

---

## 目录结构

```
src/
├── agents/
│   ├── base.py              # Agent基类 + QualityControlMixin
│   ├── coordinator.py       # 协调者/工作流引擎
│   ├── crawlers/            # 数据源爬虫
│   │   ├── base_crawler.py
│   │   ├── arxiv.py
│   │   ├── semantic_scholar.py
│   │   ├── papers_with_code.py
│   │   ├── huggingface.py
│   │   └── dblp.py
│   ├── reader.py            # 阅读专家
│   ├── analyst.py           # 技术分析师
│   ├── critic.py            # 评论家
│   ├── evaluator.py         # 评估师
│   ├── synthesizer.py       # 综合分析师
│   ├── pdf_specialist.py    # PDF处理
│   ├── reporter.py          # 报告生成
│   ├── publisher.py         # 发布
│   └── collaboration.py     # 协作模式
├── models/                  # 数据模型
├── services/
│   ├── llm.py              # LLM服务
│   ├── database.py         # 数据库
│   ├── storage.py          # 存储
│   ├── knowledge.py        # 知识库
│   ├── memory.py           # 记忆系统
│   ├── scheduler.py        # 定时任务
│   └── notification.py     # 通知
├── web/                    # Web界面
└── main.py                 # CLI入口
```

---

## 未来路线图

### 架构重构（参见 multi-agent-design-v2.md）

**Phase 1：核心简化**
- [ ] 合并 Scout/Collector/Archivist 为统一 Crawler
- [ ] 删除 Director（合并到 Coordinator）
- [ ] 删除 Editor（合并到质量门控）
- [ ] 实现质量门控服务

**Phase 2：工作流配置化**
- [ ] 定义 YAML 工作流格式
- [ ] 实现工作流解析器
- [ ] 预置核心工作流模板

**Phase 3：协作优化**
- [ ] 简化协作模式接口
- [ ] 实现按需触发逻辑（分析分歧/低置信度/重要决策）

---

### Windows 客户端开发

**Phase 1：基础版本（Tauri）**
- [ ] 项目初始化（Tauri + 复用Web前端）
- [ ] 系统托盘常驻
- [ ] 嵌入Web界面（WebView）
- [ ] 本地通知增强
- [ ] 开机自启动
- [ ] 快捷键支持（Ctrl+Shift+P）

**Phase 2：原生增强**
- [ ] 离线模式（本地缓存）
- [ ] 后台静默爬取
- [ ] 论文PDF本地管理
- [ ] 深色/浅色主题

**Phase 3：高级功能**
- [ ] 论文批注功能
- [ ] 本地知识库搜索
- [ ] 快速预览（悬浮窗）
- [ ] 剪贴板监听（自动识别论文链接）

---

### 新数据源

- [ ] Google Scholar（需反爬处理）
- [ ] OpenReview（顶会投稿）
- [ ] ACL Anthology

---

### 可观测性

- [ ] Agent执行日志追踪
- [ ] 工作流可视化
- [ ] 质量指标仪表盘
- [ ] WebSocket实时状态推送
