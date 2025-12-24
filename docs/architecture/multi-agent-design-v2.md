# PaperAgent 多Agent系统架构 v2.0

## 设计原则

1. **职责单一**：每个Agent只做一件事，做到极致
2. **流程清晰**：明确的输入→处理→输出，可追溯
3. **质量门控**：关键节点有明确的质量检查点
4. **按需协作**：协作模式由任务复杂度触发，而非固定流程
5. **多端适配**：统一后端API，支持Web/Desktop/CLI多种客户端

---

## 一、系统全景架构

```
┌─────────────────────────────────────────────────────────────────────────┐
│                              客户端层                                    │
├──────────────────┬──────────────────┬──────────────────┬────────────────┤
│   Web Frontend   │  Windows Client  │    CLI Client    │  System Tray   │
│  (FastAPI+Jinja) │   (Tauri/PyQt)   │   (Click/Typer)  │  (winotify)    │
│                  │                  │                  │                │
│  • Dashboard     │  • 原生窗口       │  • fetch         │  • 新论文通知   │
│  • 论文浏览       │  • 系统托盘       │  • analyze       │  • 报告提醒    │
│  • 报告查看       │  • 快捷操作       │  • report        │  • 错误告警    │
│  • Agent监控     │  • 离线支持       │  • daily         │                │
│  • 设置配置       │  • 本地通知       │  • status        │                │
└──────────────────┴──────────────────┴──────────────────┴────────────────┘
                                      │
                                      ▼
┌─────────────────────────────────────────────────────────────────────────┐
│                              API层 (FastAPI)                            │
├─────────────────────────────────────────────────────────────────────────┤
│  REST API                          │  WebSocket                         │
│  • /api/papers                     │  • 实时Agent状态                    │
│  • /api/analyze                    │  • 任务进度推送                     │
│  • /api/reports                    │  • 新论文通知                       │
│  • /api/agents                     │                                    │
│  • /api/scheduler                  │                                    │
└─────────────────────────────────────────────────────────────────────────┘
                                      │
                                      ▼
┌─────────────────────────────────────────────────────────────────────────┐
│                            Agent系统层                                   │
│                                                                         │
│    ┌─────────────────────────────────────────────────────────────┐     │
│    │                    Coordinator（协调者）                      │     │
│    │    • 任务分解与调度  • 工作流引擎  • Agent状态监控             │     │
│    └─────────────────────────────────────────────────────────────┘     │
│                                  │                                      │
│          ┌───────────────────────┼───────────────────────┐             │
│          ▼                       ▼                       ▼             │
│    ┌───────────┐          ┌───────────┐          ┌───────────┐        │
│    │  采集管道  │          │  分析管道  │          │  输出管道  │        │
│    │ Crawler   │    →     │ Reader    │    →     │ Reporter  │        │
│    │ PDF Proc  │          │ Analyst   │          │ Publisher │        │
│    │           │          │ Critic    │          │ Synth     │        │
│    │           │          │ Evaluator │          │           │        │
│    └───────────┘          └───────────┘          └───────────┘        │
│                                                                         │
└─────────────────────────────────────────────────────────────────────────┘
                                      │
                                      ▼
┌─────────────────────────────────────────────────────────────────────────┐
│                              服务层                                      │
├────────────┬────────────┬────────────┬────────────┬────────────────────┤
│    LLM     │  Database  │  Storage   │  Memory    │    Scheduler       │
│  (Claude)  │  (SQLite)  │   (File)   │ (Knowledge)│   (APScheduler)    │
└────────────┴────────────┴────────────┴────────────┴────────────────────┘
```

---

## 二、客户端架构

### 2.1 当前实现

| 客户端 | 技术栈 | 状态 | 功能 |
|--------|--------|------|------|
| **Web** | FastAPI + Jinja2 + Tailwind | ✅ 已实现 | Dashboard、论文库、报告、Agent状态、设置 |
| **CLI** | Python Click | ✅ 已实现 | fetch、analyze、report、daily、status |
| **通知** | winotify | ✅ 已实现 | 新论文、报告、错误通知 |
| **Desktop** | - | 🔲 规划中 | 原生Windows客户端 |

### 2.2 Windows客户端规划

**技术选型对比：**

| 方案 | 优点 | 缺点 | 推荐场景 |
|------|------|------|----------|
| **Tauri** | 轻量(<10MB)、Rust后端、现代Web前端 | 需学习Rust | 轻量级、跨平台 |
| **PyQt6** | Python原生、功能完整 | 包较大(~100MB) | 复杂UI、Python生态 |
| **Electron** | Web技术、生态成熟 | 资源占用大(~200MB) | 快速开发、已有Web前端 |

**推荐方案：Tauri + 复用Web前端**

```
┌─────────────────────────────────────────────────────────┐
│                    Tauri Windows App                     │
├─────────────────────────────────────────────────────────┤
│  ┌─────────────────────────────────────────────────┐    │
│  │           WebView (复用现有Web前端)               │    │
│  │  • Dashboard      • 论文浏览                     │    │
│  │  • 报告查看        • 设置                        │    │
│  └─────────────────────────────────────────────────┘    │
│                                                          │
│  ┌─────────────────────────────────────────────────┐    │
│  │              Rust Backend (Tauri)                │    │
│  │  • 系统托盘        • 开机自启动                   │    │
│  │  • 本地通知        • 快捷键                       │    │
│  │  • 文件操作        • 进程管理                     │    │
│  └─────────────────────────────────────────────────┘    │
│                          │                               │
│                          ▼                               │
│  ┌─────────────────────────────────────────────────┐    │
│  │           PaperAgent Backend (Python)            │    │
│  │         作为子进程或本地HTTP服务运行               │    │
│  └─────────────────────────────────────────────────┘    │
└─────────────────────────────────────────────────────────┘
```

**客户端功能规划：**

```yaml
windows_client:
  # Phase 1: 基础功能
  v1.0:
    - 系统托盘常驻
    - 嵌入Web界面
    - 本地通知增强
    - 开机自启动
    - 快捷键支持 (Ctrl+Shift+P 打开)

  # Phase 2: 原生增强
  v2.0:
    - 离线模式 (本地缓存)
    - 后台静默爬取
    - 论文PDF本地管理
    - 深色/浅色主题
    - 多窗口支持

  # Phase 3: 高级功能
  v3.0:
    - 论文批注功能
    - 本地知识库搜索
    - 快速预览 (悬浮窗)
    - 剪贴板监听 (自动识别论文链接)
```

---

## 三、Agent角色重构（3层9角色）

```
┌─────────────────────────────────────────────────────────────────┐
│                         用户请求                                 │
└─────────────────────────────┬───────────────────────────────────┘
                              ▼
┌─────────────────────────────────────────────────────────────────┐
│                    Coordinator（协调者）                          │
│  ┌─────────────────────────────────────────────────────────┐    │
│  │  • 任务分解与调度                                         │    │
│  │  • 工作流引擎                                            │    │
│  │  • Agent状态监控                                         │    │
│  │  • 结果聚合                                              │    │
│  └─────────────────────────────────────────────────────────┘    │
└─────────────────────────────┬───────────────────────────────────┘
                              │
        ┌─────────────────────┼─────────────────────┐
        ▼                     ▼                     ▼
┌───────────────┐     ┌───────────────┐     ┌───────────────┐
│   采集管道     │     │   分析管道     │     │   输出管道     │
│  (Pipeline)   │     │  (Pipeline)   │     │  (Pipeline)   │
└───────────────┘     └───────────────┘     └───────────────┘
```

---

## 二、Agent角色重构（3层9角色）

### 第一层：数据采集层（2个Agent）

| Agent | 职责 | 输入 | 输出 |
|-------|------|------|------|
| **Crawler** | 从多源获取论文元数据 | 数据源配置、查询条件 | `List[Paper]` |
| **PDFProcessor** | PDF下载、解析、结构化 | Paper对象、PDF URL | `PDFContent` |

```python
# Crawler 统一接口
class Crawler(Agent):
    """统一的论文采集Agent，内部管理多个数据源适配器"""
    adapters: dict[str, SourceAdapter]  # arXiv, SemanticScholar, HuggingFace...

    async def fetch(self, sources: list[str], query: Query) -> list[Paper]
    async def fetch_latest(self, sources: list[str], limit: int) -> list[Paper]

# PDFProcessor 统一接口
class PDFProcessor(Agent):
    """PDF处理Agent，负责下载和解析"""

    async def process(self, paper: Paper) -> PDFContent
    async def extract_figures(self, pdf: PDFContent) -> list[Figure]
```

### 第二层：分析层（4个Agent）

| Agent | 职责 | 输入 | 输出 | 质量指标 |
|-------|------|------|------|----------|
| **Reader** | 阅读理解、信息提取 | Paper/PDFContent | `ReadingNote` | 完整度 |
| **Analyst** | 技术深度分析 | ReadingNote | `TechnicalAnalysis` | 准确度 |
| **Critic** | 批判性评估 | TechnicalAnalysis | `CriticalReview` | 客观度 |
| **Evaluator** | 多维度评分 | CriticalReview | `Evaluation` | 一致性 |

```python
# 分析管道流程
ReadingNote = await reader.read(paper)        # 提取关键信息
TechAnalysis = await analyst.analyze(note)    # 技术深度分析
CritReview = await critic.review(analysis)    # 批判性评估
Evaluation = await evaluator.score(review)    # 最终评分

# 每个分析结果都包含置信度
class AnalysisResult(BaseModel):
    content: dict
    confidence: float           # 0.0-1.0
    needs_review: bool          # confidence < 0.7 时为 True
    reasoning: str              # 分析依据
```

### 第三层：输出层（3个Agent）

| Agent | 职责 | 输入 | 输出 |
|-------|------|------|------|
| **Synthesizer** | 跨论文综合分析 | `list[Evaluation]` | `SynthesisReport` |
| **Reporter** | 报告生成 | Analysis/Synthesis | `Report` |
| **Publisher** | 多渠道发布 | Report | `PublishResult` |

```python
# 输出管道流程
synthesis = await synthesizer.synthesize(evaluations)  # 跨论文分析
report = await reporter.generate(synthesis, template)   # 生成报告
result = await publisher.publish(report, channels)      # 发布
```

---

## 三、工作流定义

### 3.1 核心工作流

```yaml
# 工作流配置格式
workflows:
  # 1. 单篇论文分析
  single_paper_analysis:
    trigger: "analyze_paper"
    steps:
      - agent: PDFProcessor
        action: process
        output: pdf_content
      - agent: Reader
        action: read
        input: pdf_content
        output: reading_note
      - agent: Analyst
        action: analyze
        input: reading_note
        output: tech_analysis
      - agent: Critic
        action: review
        input: tech_analysis
        output: critical_review
        condition: "tech_analysis.confidence < 0.9"  # 高置信度可跳过
      - agent: Evaluator
        action: score
        input: critical_review
        output: evaluation

  # 2. 每日论文追踪
  daily_digest:
    trigger: "cron:0 8 * * *"
    steps:
      - agent: Crawler
        action: fetch_latest
        params: { sources: ["arxiv", "huggingface"], limit: 50 }
        output: papers
      - agent: Reader
        action: quick_scan
        input: papers
        output: filtered_papers
        parallel: true
      - agent: Analyst
        action: analyze_batch
        input: filtered_papers
        output: analyses
        parallel: true
      - agent: Synthesizer
        action: daily_summary
        input: analyses
        output: synthesis
      - agent: Reporter
        action: generate
        input: synthesis
        params: { template: "daily_digest" }
        output: report
      - agent: Publisher
        action: publish
        input: report
        params: { channels: ["file", "notification"] }

  # 3. 深度研究
  deep_research:
    trigger: "research_topic"
    steps:
      - agent: Crawler
        action: search
        input: query
        output: papers
      - parallel:
          - agent: PDFProcessor
            action: batch_process
            input: papers
          - agent: Reader
            action: deep_read_batch
            input: papers
      - agent: Analyst
        action: comparative_analysis
        input: readings
        output: comparison
      - agent: Synthesizer
        action: research_synthesis
        input: comparison
        output: synthesis
      - collaboration:
          mode: discussion
          participants: [Analyst, Critic, Synthesizer]
          topic: synthesis
          max_rounds: 3
      - agent: Reporter
        action: generate
        params: { template: "research_report" }
```

### 3.2 质量门控点

```
┌─────────────────────────────────────────────────────────────────┐
│                        质量门控流程                              │
├─────────────────────────────────────────────────────────────────┤
│                                                                  │
│  Gate 1: 数据质量                                                │
│  ├─ 位置：Crawler输出后                                          │
│  ├─ 检查：数据完整性、去重、格式规范                              │
│  └─ 动作：过滤不合格数据，记录日志                                │
│                                                                  │
│  Gate 2: 分析质量                                                │
│  ├─ 位置：Analyst输出后                                          │
│  ├─ 检查：置信度 >= 0.7，关键字段非空                            │
│  └─ 动作：低置信度触发Critic评审                                  │
│                                                                  │
│  Gate 3: 报告质量                                                │
│  ├─ 位置：Reporter输出后                                         │
│  ├─ 检查：格式正确、内容完整、无明显错误                          │
│  └─ 动作：不合格返回重新生成                                      │
│                                                                  │
│  Gate 4: 发布审批（可选）                                        │
│  ├─ 位置：Publisher执行前                                        │
│  ├─ 检查：重要报告需人工确认                                      │
│  └─ 动作：等待审批或自动发布                                      │
│                                                                  │
└─────────────────────────────────────────────────────────────────┘
```

---

## 四、协作模式

### 4.1 何时触发协作

| 场景 | 触发条件 | 协作模式 |
|------|----------|----------|
| 分析分歧 | 同一论文多次分析结果差异 > 30% | Discussion |
| 低置信度 | 分析置信度 < 0.6 | Review |
| 重要决策 | 选择Top N论文推荐 | Voting |
| 深度研究 | 用户指定深度研究模式 | Discussion |

### 4.2 协作模式简化

```python
class CollaborationMode(Enum):
    DISCUSSION = "discussion"  # 多Agent讨论达成共识
    REVIEW = "review"          # 单向评审，给出改进意见
    VOTING = "voting"          # 投票决策

# 简化的协作接口
class CollaborationSession:
    async def discuss(
        self,
        topic: str,
        participants: list[Agent],
        initial_input: dict,
        max_rounds: int = 3,
    ) -> ConsensusResult

    async def review(
        self,
        subject: dict,
        reviewers: list[Agent],
    ) -> ReviewResult

    async def vote(
        self,
        options: list[dict],
        voters: list[Agent],
        weights: dict[str, float] = None,
    ) -> VoteResult
```

---

## 五、数据模型

### 5.1 核心数据流

```
Paper → PDFContent → ReadingNote → TechnicalAnalysis → CriticalReview → Evaluation
                                                                              │
                                                                              ▼
                                                                      SynthesisReport
                                                                              │
                                                                              ▼
                                                                          Report
```

### 5.2 关键数据结构

```python
# 阅读笔记
class ReadingNote(BaseModel):
    paper_id: str
    summary: str                    # 一句话总结
    problem: str                    # 研究问题
    method: str                     # 方法概述
    contribution: list[str]         # 主要贡献
    results: dict                   # 关键结果
    limitations: list[str]          # 局限性
    confidence: float
    read_depth: str                 # quick | standard | deep

# 技术分析
class TechnicalAnalysis(BaseModel):
    paper_id: str
    methodology: dict               # 方法论详解
    innovation_points: list[str]    # 创新点
    technical_details: dict         # 技术细节
    complexity: dict                # 复杂度分析
    reproducibility: float          # 可复现性评分
    confidence: float

# 批判评审
class CriticalReview(BaseModel):
    paper_id: str
    strengths: list[str]
    weaknesses: list[str]
    questions: list[str]            # 存疑点
    assumptions_valid: bool         # 假设是否合理
    experiments_rigorous: bool      # 实验是否严谨
    claims_supported: bool          # 结论是否有支撑
    confidence: float

# 综合评估
class Evaluation(BaseModel):
    paper_id: str
    scores: dict[str, float]        # innovation, impact, rigor, clarity
    overall_score: float
    recommendation: str             # must_read | recommended | optional | skip
    target_audience: list[str]
    confidence: float
```

---

## 六、配置管理

```python
# config.py 配置结构
class PaperAgentConfig(BaseModel):
    # LLM配置
    llm: LLMConfig = LLMConfig(
        default_model="claude-sonnet-4-20250514",
        high_precision_model="claude-sonnet-4-20250514",  # 分析任务
        fast_model="claude-3-5-haiku-20241022",           # 筛选任务
    )

    # 数据源配置
    sources: SourceConfig = SourceConfig(
        enabled=["arxiv", "semantic_scholar", "huggingface", "pwc", "dblp"],
        default_limit=50,
        categories=["cs.AI", "cs.LG", "cs.CL", "cs.CV"],
    )

    # 质量控制配置
    quality: QualityConfig = QualityConfig(
        min_confidence=0.7,
        enable_critic_review=True,
        auto_publish_threshold=0.9,  # 高于此阈值自动发布
    )

    # 工作流配置
    workflow: WorkflowConfig = WorkflowConfig(
        enable_parallel=True,
        max_parallel_tasks=5,
        timeout_seconds=300,
    )

    # 输出配置
    output: OutputConfig = OutputConfig(
        default_channels=["file"],
        report_dir="data/reports",
        enable_notification=True,
    )
```

---

## 七、与v1.0的对比

| 方面 | v1.0 (当前) | v2.0 (新设计) |
|------|-------------|---------------|
| Agent数量 | 15个角色 | 9个核心Agent |
| 层次结构 | 5层 | 3层（采集/分析/输出） |
| 协作触发 | 固定流程 | 按需触发 |
| 质量控制 | 分散在多个Agent | 统一门控点 |
| 工作流 | 代码硬编码 | YAML配置化 |
| 数据流 | 不明确 | 明确定义 |

### 迁移策略

1. **Agent合并**
   - Scout + Collector + Archivist → Crawler
   - Writer → Reporter（已实现）
   - PDF Specialist → PDFProcessor
   - 删除 Connector、TrendWatcher（功能合并到 Synthesizer）
   - 删除 Editor（功能合并到质量门控）
   - 删除 Director（功能合并到 Coordinator）

2. **保留的Agent**
   - Reader（保留）
   - Analyst（保留）
   - Critic（保留）
   - Evaluator（保留）
   - Synthesizer（保留，增强）
   - Reporter（保留）
   - Publisher（保留）

3. **新增**
   - 工作流引擎（Coordinator增强）
   - 质量门控服务（新）

---

## 八、实现优先级

### Phase 1：核心简化
- [ ] 合并 Crawler Agent
- [ ] 简化 Coordinator 为工作流引擎
- [ ] 实现质量门控服务

### Phase 2：工作流配置化
- [ ] 定义 YAML 工作流格式
- [ ] 实现工作流解析器
- [ ] 预置核心工作流

### Phase 3：协作优化
- [ ] 简化协作模式接口
- [ ] 实现按需触发逻辑
- [ ] 添加协作结果追踪

### Phase 4：可观测性
- [ ] Agent执行日志
- [ ] 工作流追踪
- [ ] 质量指标仪表盘
