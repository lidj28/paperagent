# PaperAgent 开发规范

## 敏捷开发流程

### Sprint计划

| Sprint | 目标 | 状态 |
|--------|------|------|
| Sprint 1 | 项目骨架 + 配置 + 数据模型 + Agent基类 + arXiv爬虫 | ✅ 完成 |
| Sprint 2 | LLM服务 + Reader/Analyst/Critic Agent | ✅ 完成 |
| Sprint 3 | PDF全文分析系统 | ✅ 完成 |
| Sprint 4 | 知识库 + 记忆机制 + Agent学习能力 | ✅ 完成 |
| Sprint 5 | Reporter + Publisher + 报告输出 | ✅ 完成 |
| Sprint 6 | Web界面 + 定时任务 + Windows客户端 | ✅ 完成 |

### 开发原则

1. **每个Sprint结束后必须Git提交**
2. **先实现MVP，再迭代优化**
3. **每个功能模块都要有测试**
4. **代码提交前运行质量检查**

---

## 质量检验机制（重要！）

### 代码层面

```bash
# 提交前必须运行
ruff check src/          # Linting
mypy src/                # 类型检查
pytest tests/ -v         # 单元测试
```

### Agent系统层面（多层审核）

```
┌────────────────────────────────────────────────────┐
│              质量检验流水线                         │
├────────────────────────────────────────────────────┤
│                                                    │
│  Level 1: 数据验证 (Archivist)                     │
│  ├─→ 数据完整性检查                                │
│  ├─→ 格式规范检查                                  │
│  └─→ 重复内容检测                                  │
│                                                    │
│  Level 2: 分析评审 (Critic Agent) ⭐关键           │
│  ├─→ 论文质量评估                                  │
│  ├─→ 分析合理性检查                                │
│  ├─→ 标记存疑内容                                  │
│  └─→ 可复现性检查                                  │
│                                                    │
│  Level 3: 内容审核 (Editor Agent)                  │
│  ├─→ 报告准确性                                    │
│  ├─→ 表达清晰度                                    │
│  └─→ 逻辑一致性                                    │
│                                                    │
│  Level 4: 最终审批 (Director)                      │
│  ├─→ 重要报告人工确认                              │
│  └─→ 用户反馈处理                                  │
│                                                    │
└────────────────────────────────────────────────────┘
```

### 置信度标注

所有分析结果必须包含：
- `confidence: float` (0.0-1.0)
- `needs_human_review: bool` (confidence < 0.5 时为 True)
- `uncertainty_reason: Optional[str]`

### 配置项 (config.py -> QualityConfig)

```python
enable_critic_review: bool = True      # 启用Critic评审
critic_strictness: float = 0.7         # 严格程度
min_confidence_threshold: float = 0.7  # 最低置信度
enable_discussion_mode: bool = True    # 启用Agent讨论模式
max_discussion_rounds: int = 5         # 最大讨论轮数
```

---

## Git提交规范

```bash
# 功能完成后
git add .
git commit -m "feat(模块): 简要描述"

# 类型前缀
feat:     新功能
fix:      Bug修复
refactor: 重构
test:     测试
docs:     文档
```

---

## 关键Agent角色（不可遗漏）

### 质量控制相关Agent

1. **Critic (评论家)** - 批判性评估论文和分析结果
2. **Editor (编辑)** - 报告内容质量把控
3. **Evaluator (评估师)** - 多维度评分
4. **Validator** - 数据验证

### Critic Agent职责

```
评估维度：
├── 假设合理性：前提是否站得住脚？
├── 实验严谨性：基线对比是否公平？
├── 结论可靠性：是否存在过度声称？
├── 可复现性：是否提供代码和数据？
└── 伦理问题：偏见、隐私、安全
```

---

## 文件结构

```
src/
├── agents/
│   ├── base.py           # Agent基类 (含记忆系统集成)
│   ├── coordinator.py    # 协调者 (增强版：工作流+协作模式)
│   ├── collaboration.py  # 协作模式 (Discussion/Review/Voting) ⭐新
│   ├── director.py       # 总监 ⭐新 (全局决策)
│   ├── crawlers/         # 爬虫Agents
│   ├── reader.py         # 阅读专家 (知识库集成)
│   ├── analyst.py        # 技术分析师 (知识库集成)
│   ├── critic.py         # 评论家 ⭐质量检验 (模式学习)
│   ├── pdf_specialist.py # PDF全文分析
│   ├── evaluator.py      # 评估师 ⭐质量检验 ⭐新
│   ├── synthesizer.py    # 综合分析师 ⭐新 (跨论文分析)
│   ├── editor.py         # 编辑 ⭐质量检验 ⭐新
│   ├── reporter.py       # 报告生成
│   └── publisher.py      # 发布
├── models/               # 数据模型
├── services/             # 核心服务
│   ├── llm.py           # Claude API
│   ├── storage.py       # 存储
│   ├── knowledge.py     # 知识库系统
│   ├── memory.py        # 记忆机制
│   ├── scheduler.py     # 定时任务调度 ⭐新
│   ├── notification.py  # Windows桌面通知 ⭐新
│   └── quality.py       # 质量检验服务
├── web/                  # Web界面 ⭐新
│   ├── app.py           # FastAPI应用
│   └── templates/       # Jinja2模板
└── tests/               # 测试
```

---

## 知识库与记忆机制

### 知识库 (KnowledgeBase)
- 论文知识存储 (PaperKnowledge)
- 研究主题追踪 (ResearchTopic)
- 用户偏好学习 (UserPreference)
- 相似论文检索

### 记忆系统 (MemorySystem)
- 短期记忆：当前会话上下文
- 工作记忆：当前任务状态
- 长期记忆：持久化经验和知识
- 模式学习：分析模式积累

### Agent学习能力
- 自动记录任务结果和经验
- 根据历史模式优化分析
- 从用户反馈中学习偏好

---

## 论文数据源（多样化）

| 数据源 | 状态 | 特点 |
|--------|------|------|
| **arXiv** | ✅ 已实现 | AI领域最主流预印本，有官方API |
| **Semantic Scholar** | ✅ 已实现 | 提供引用分析和影响力数据 |
| **Papers With Code** | ✅ 已实现 | 关联代码仓库，实用性强 |
| **HuggingFace Papers** | ✅ 已实现 | 开源模型社区热门论文 |
| **DBLP** | ✅ 已实现 | 计算机领域权威文献库 |
| Google Scholar | 🔲 待实现 | 需要反爬处理 |
| OpenReview | 🔲 待实现 | 顶会投稿论文 |

---

## 当前进度

- [x] 架构设计文档
- [x] Git初始化
- [x] 项目配置 (pyproject.toml)
- [x] 配置管理 (config.py) - 包含QualityConfig
- [x] 数据模型 (models/)
- [x] Agent基类 (agents/base.py) - 集成记忆系统
- [x] Coordinator协调者
- [x] 多数据源爬虫 (arXiv, Semantic Scholar, Papers With Code, HuggingFace, DBLP)
- [x] LLM服务 (Claude API) - 支持文本/PDF/图像
- [x] 分析Agents (Reader/Analyst) - 集成知识库
- [x] 质量检验Agent (Critic) ⭐ - 支持模式学习
- [x] PDF全文分析 (PDFSpecialist)
- [x] CLI主入口 (fetch/analyze/status/demo)
- [x] 知识库系统 (knowledge.py) ⭐
- [x] 记忆机制 (memory.py) ⭐
- [x] Agent学习能力集成 ⭐
- [x] Reporter报告生成Agent ⭐新
- [x] Publisher多渠道发布Agent ⭐新
- [x] CLI报告命令 (report/daily) ⭐新
- [x] Director总监Agent ⭐新 (全局决策审批)
- [x] Evaluator评估师Agent ⭐新 (多维度评分)
- [x] Synthesizer综合分析师Agent ⭐新 (跨论文分析)
- [x] Editor编辑Agent ⭐新 (内容质量把控)
- [x] 协作模式系统 ⭐新 (Discussion/Review/Voting)
- [x] Coordinator增强 ⭐新 (工作流引擎+协作编排)
- [x] Web界面 ⭐新 (FastAPI + Tailwind CSS)
- [x] 定时任务调度 ⭐新 (APScheduler)
- [x] Windows桌面通知 ⭐新 (winotify)
