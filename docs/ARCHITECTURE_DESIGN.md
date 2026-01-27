# PaperAgent 系统架构设计

> 详细的模块划分、职责定义与模块间关系

---

## 一、系统全景图

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                           PaperAgent 系统架构                                │
├─────────────────────────────────────────────────────────────────────────────┤
│                                                                             │
│  ┌─────────────────────────────────────────────────────────────────────┐   │
│  │                      表现层 (Presentation Layer)                      │   │
│  │  ┌──────────────┐  ┌──────────────┐  ┌──────────────────────────┐   │   │
│  │  │ Tauri Shell  │  │  Vue 3 SPA   │  │    System Tray          │   │   │
│  │  │  (Windows)   │◄─┤  (Frontend)  │  │    (Notification)       │   │   │
│  │  └──────────────┘  └──────┬───────┘  └──────────────────────────┘   │   │
│  └───────────────────────────┼─────────────────────────────────────────┘   │
│                              │ HTTP/WebSocket                               │
│  ┌───────────────────────────▼─────────────────────────────────────────┐   │
│  │                       API 层 (API Layer)                             │   │
│  │  ┌──────────────┐  ┌──────────────┐  ┌──────────────────────────┐   │   │
│  │  │ Paper Routes │  │ Agent Routes │  │    Chat Routes           │   │   │
│  │  ├──────────────┤  ├──────────────┤  ├──────────────────────────┤   │   │
│  │  │Report Routes │  │Crawler Routes│  │    Settings Routes       │   │   │
│  │  └──────────────┘  └──────────────┘  └──────────────────────────┘   │   │
│  └───────────────────────────┬─────────────────────────────────────────┘   │
│                              │                                              │
│  ┌───────────────────────────▼─────────────────────────────────────────┐   │
│  │                     业务层 (Business Layer)                          │   │
│  │  ┌─────────────────────────────────────────────────────────────┐    │   │
│  │  │                   Agent 协作系统                              │    │   │
│  │  │  ┌─────────┐ ┌─────────┐ ┌─────────┐ ┌─────────┐           │    │   │
│  │  │  │ Reader  │→│ Analyst │→│ Critic  │→│Evaluator│           │    │   │
│  │  │  └─────────┘ └─────────┘ └─────────┘ └─────────┘           │    │   │
│  │  │  ┌─────────┐ ┌─────────┐ ┌─────────┐ ┌─────────┐           │    │   │
│  │  │  │ Crawler │ │ Lecture │ │Reporter │ │  PDF    │           │    │   │
│  │  │  └─────────┘ └─────────┘ └─────────┘ │Specialist│          │    │   │
│  │  │                                       └─────────┘           │    │   │
│  │  └─────────────────────────────────────────────────────────────┘    │   │
│  │  ┌──────────────┐  ┌──────────────┐  ┌──────────────────────────┐   │   │
│  │  │   Pipeline   │  │  Scheduler   │  │    Coordinator          │   │   │
│  │  │   Manager    │  │   Service    │  │    (Task Router)        │   │   │
│  │  └──────────────┘  └──────────────┘  └──────────────────────────┘   │   │
│  └───────────────────────────┬─────────────────────────────────────────┘   │
│                              │                                              │
│  ┌───────────────────────────▼─────────────────────────────────────────┐   │
│  │                    能力层 (Capability Layer)                         │   │
│  │  ┌──────────────┐  ┌──────────────┐  ┌──────────────────────────┐   │   │
│  │  │ LLM Provider │  │    Tools     │  │    Knowledge Base        │   │   │
│  │  │  (Claude)    │  │   Registry   │  │    (RAG + Memory)        │   │   │
│  │  └──────────────┘  └──────────────┘  └──────────────────────────┘   │   │
│  │  ┌──────────────┐  ┌──────────────┐  ┌──────────────────────────┐   │   │
│  │  │ MCP Manager  │  │   Skills     │  │    Quality Gate          │   │   │
│  │  │              │  │   Engine     │  │                          │   │   │
│  │  └──────────────┘  └──────────────┘  └──────────────────────────┘   │   │
│  └───────────────────────────┬─────────────────────────────────────────┘   │
│                              │                                              │
│  ┌───────────────────────────▼─────────────────────────────────────────┐   │
│  │                   基础设施层 (Infrastructure Layer)                   │   │
│  │  ┌──────────────┐  ┌──────────────┐  ┌──────────────────────────┐   │   │
│  │  │   Database   │  │   Storage    │  │    Cache                 │   │   │
│  │  │   (SQLite)   │  │   (Files)    │  │    (Memory)              │   │   │
│  │  └──────────────┘  └──────────────┘  └──────────────────────────┘   │   │
│  │  ┌──────────────┐  ┌──────────────┐  ┌──────────────────────────┐   │   │
│  │  │  Resilience  │  │ Observability│  │    Error Handling        │   │   │
│  │  │(Circuit/Retry)│ │(Trace/Log)   │  │                          │   │   │
│  │  └──────────────┘  └──────────────┘  └──────────────────────────┘   │   │
│  └─────────────────────────────────────────────────────────────────────┘   │
│                                                                             │
└─────────────────────────────────────────────────────────────────────────────┘
```

---

## 二、核心模块详细设计

### 2.1 表现层模块

#### 2.1.1 Tauri Shell 模块
- **位置**: `src-tauri/`
- **职责**: Windows 桌面应用容器、后端进程管理、系统托盘、安全存储
- **依赖**: FastAPI Backend (HTTP), Windows API
- **接口**: Tauri Commands (store_api_key, get_api_key), Tauri Events (backend-ready)

#### 2.1.2 Vue Frontend 模块
- **位置**: `src/web/frontend/`
- **职责**: 用户界面渲染、状态管理、API 通信、PDF 预览交互
- **依赖**: FastAPI Backend (HTTP/WebSocket)
- **页面模块**: Dashboard, Papers, PDF Chat, Lecture, Knowledge, Reports, Agents, Crawler, Settings

---

### 2.2 API 层模块

#### 2.2.1 FastAPI Backend
- **位置**: `src/web/app.py`, `src/web/*_routes.py`
- **职责**: HTTP API 网关、请求验证、WebSocket 管理
- **路由**:
  - `/api/papers` - 论文 CRUD
  - `/api/agents` - Agent 状态和任务
  - `/api/chat` - PDF 问答
  - `/api/reports` - 报告管理
  - `/api/crawler` - 爬虫控制
  - `/api/lectures` - 精讲管理
  - `/api/knowledge` - 知识库
  - `/api/settings` - 配置
  - `/api/scheduler` - 任务调度

---

### 2.3 业务层模块

#### 2.3.1 Agent 协作系统

**数据采集 Agent**:
```
Crawler Agent
├── ArxivAdapter
├── SemanticScholarAdapter
├── HuggingFaceAdapter
├── PapersWithCodeAdapter
├── DBLPAdapter
├── OpenReviewAdapter
├── ACLAnthologyAdapter
└── CVFAdapter
输出: Paper[] (去重、标准化)
```

**分析 Pipeline (单向数据流)**:
```
Paper → Reader → Analyst → [Critic] → Evaluator
          │          │         │          │
          ▼          ▼         ▼          ▼
     ReadingNote  Technical  Critic    Final
                  Analysis   Report  Evaluation
```

**各 Agent 职责**:

| Agent | 输入 | 输出 | 职责 |
|-------|------|------|------|
| Reader | Paper | ReadingNote | 深度阅读，提取结构化信息 |
| Analyst | ReadingNote | TechnicalAnalysis | 技术分析，SOTA对比，初始评分 |
| Critic | ReadingNote + TechnicalAnalysis | CriticReport | 批判性评估，问题识别，声称验证 |
| Evaluator | TechnicalAnalysis + CriticReport? | FinalEvaluation | 评分聚合，用户偏好应用 |
| Lecture | Paper + ReadingNote | LectureContent | 生成精讲内容 |
| PDF Specialist | PDF URL/Path | Document | PDF 下载、解析、图表提取 |
| Reporter | Papers + Evaluations | Report | 生成报告 |

#### 2.3.2 数据契约模型

> **版本: v2.1** - 新增结构化证据模型，支持证据可追溯、评分可解释

**核心证据结构 (v2.1新增)**:
```
Evidence:
  - content: string           # 证据内容（必填）
  - evidence_type: EvidenceType  # 类型: text | table | figure | formula | code | citation | section
  - location: EvidenceLocation   # 位置信息
    - page_index: int?        # 页码 (0-based)
    - section: string?        # 章节名称
    - bbox: {x0,y0,x1,y1}?    # 归一化边界框
    - element_id: string?     # 关联的 DocumentElement ID
  - confidence: 0-1           # 证据可靠性
  - snippet: string?          # 原文片段（用于漂移检测）
  - source: string?           # 来源标记
```

**ReadingNote (Reader输出)**:
```
ReadingNote:
  - paper_type: method | system | empirical | survey | theory | benchmark | position
  - problem_statement: string
  - main_contributions: ExtractedClaim[]  # v2.1: 支持 evidence 字段
  - methodology: ExtractedMethod
  - experiments: ExtractedExperiment?
  - acknowledged_limitations: ExtractedLimitation[]
  - extraction_confidence: 0-1
```

**TechnicalAnalysis (Analyst输出)**:
```
TechnicalAnalysis:
  - innovation: InnovationAnalysis
    - innovation_type: paradigm_shift | major_improvement | incremental | combination | application
  - rigor: RigorAnalysis
  - scores: dict[str, DimensionScore]
    - DimensionScore.evidence: list[Evidence | str]  # v2.1: 支持结构化证据
  - technical_depth: string (min 100 chars)
  - analysis_confidence: 0-1
  - needs_critic_review: bool (auto-triggered when confidence < 0.7)
```

**CriticReport (Critic输出)**:
```
CriticReport:
  - issues: CriticIssue[]
    - severity: CRITICAL | MAJOR | MINOR
    - evidence: Evidence | str  # v2.1: 支持结构化证据
  - claim_verifications: ClaimVerification[]
    - supporting_evidence: list[Evidence]?  # v2.1新增
  - score_adjustments: ScoreAdjustment[]
  - reproducibility_score: 0-1
```

**FinalEvaluation (Evaluator输出)**:
```
FinalEvaluation:
  - final_score: 1-10
  - recommendation: MUST_READ | RECOMMENDED | OPTIONAL | SKIP
  - aggregated_scores: dict[str, AggregatedScore]
  - score_breakdown: dict  # 评分分解详情
```

#### 2.3.3 Pipeline Manager
- **位置**: `src/services/pipeline.py`
- **职责**: 管理 Agent 执行流程、确保数据单向流动、质量门控、错误处理
- **配置**: enable_critic, critic_threshold, quality_gate_enabled, timeout_per_step, max_retries

#### 2.3.4 Coordinator
- **位置**: `src/agents/coordinator.py`
- **职责**: 任务路由、Agent 生命周期管理、复杂度判断
- **任务复杂度**: QUICK | STANDARD | DEEP | RESEARCH
- **协作模式**: Pipeline | Discussion | Review | Voting

#### 2.3.5 Scheduler Service
- **位置**: `src/services/scheduler.py`
- **职责**: 定时任务管理
- **任务类型**: daily_crawl, daily_analyze, daily_report, weekly_report, cleanup

---

### 2.4 能力层模块

#### 2.4.1 LLM Provider
- **位置**: `src/services/llm_provider.py`
- **职责**: LLM API 封装、多模型支持、成本控制
- **模型**: Claude Opus (复杂) | Sonnet (标准) | Haiku (快速)
- **保护**: 熔断器、重试、超时、速率限制

#### 2.4.2 Knowledge Base
- **位置**: `src/services/rag.py`, `src/services/memory_v2.py`
- **职责**: 知识存储和检索、用户偏好学习、Agent 记忆管理、RAG 增强
- **组件**: Short-term Memory, Long-term Memory, RAG Retriever
- **知识类型**: SOTA 信息、领域术语、用户偏好、论文笔记、分析模式

#### 2.4.3 Tools Registry
- **位置**: `src/services/tools.py`
- **职责**: 工具注册和发现、工具调用执行、权限控制
- **内置工具**: web_search, arxiv_search, pdf_download, code_search, citation_lookup

#### 2.4.4 MCP Manager (待实现)
- **位置**: `src/services/mcp.py`
- **职责**: MCP Server 配置管理、工具发现和注册、通信管理
- **通信**: JSON-RPC over stdio

#### 2.4.5 Skills Engine (待实现)
- **位置**: `src/services/skills.py`
- **职责**: Skill 定义和加载、执行、编排
- **内置 Skills**: quick_analysis, deep_analysis, comparison, trend_analysis, lecture_generation

---

### 2.5 基础设施层模块

#### 2.5.1 Database
- **位置**: `src/services/database.py`
- **表**: papers, reports, lectures, pdf_chat_sessions, pdf_chat_messages, knowledge_items, scheduled_tasks

#### 2.5.2 Storage
- **位置**: `src/services/storage.py`
- **职责**: 论文 CRUD、PDF 文件管理、分析结果存储
- **文件结构**: data/papers.db, data/pdfs/, data/exports/, data/cache/, data/logs/

#### 2.5.3 Resilience
- **位置**: `src/services/resilience.py`
- **组件**: Circuit Breaker, Retry (Exponential Backoff), Timeout

---

## 三、模块间依赖关系

```
┌─────────────────────────────────────────────────────────────────┐
│                         依赖层级图                               │
├─────────────────────────────────────────────────────────────────┤
│                                                                  │
│  Layer 5 (表现层)                                                │
│  └── Tauri Shell ◄── Vue Frontend                               │
│                         │                                        │
│  Layer 4 (API层)        │                                        │
│  └── FastAPI Backend ◄──┘                                        │
│         │                                                        │
│  Layer 3 (业务层)       │                                        │
│  ├── Scheduler ─────────┤                                        │
│  ├── Coordinator ───────┤                                        │
│  └── Pipeline Manager ──┤                                        │
│         │               │                                        │
│  └── Agent System ◄─────┘                                        │
│         │                                                        │
│  Layer 2 (能力层)       │                                        │
│  ├── LLM Provider ◄─────┤                                        │
│  ├── Knowledge Base ◄───┤                                        │
│  ├── Tools Registry ◄───┤                                        │
│  ├── MCP Manager ◄──────┤                                        │
│  └── Skills Engine ◄────┘                                        │
│         │                                                        │
│  Layer 1 (基础设施层)   │                                        │
│  ├── Database ◄─────────┤                                        │
│  ├── Storage ◄──────────┤                                        │
│  ├── Resilience ◄───────┤                                        │
│  └── Observability ◄────┘                                        │
│                                                                  │
└─────────────────────────────────────────────────────────────────┘
```

---

## 四、数据流图

### 4.1 论文采集与分析流程
```
[定时触发] → Crawler → Paper[] → Storage
                                    │
                                    ▼
                              Pipeline Manager
                                    │
    ┌───────────────────────────────┼───────────────────────────┐
    ▼                               ▼                           ▼
  Reader                        Analyst                      Critic
    │                               │                           │
    ▼                               ▼                           ▼
ReadingNote ──────────────► TechnicalAnalysis ──────────► CriticReport
                                                               │
                                    ┌──────────────────────────┘
                                    ▼
                                Evaluator
                                    │
                                    ▼
                            FinalEvaluation → Storage
```

### 4.2 PDF 问答流程
```
[用户上传PDF] → PDF Specialist → Document → Storage
                                              │
[用户选区提问] ─────────────────────────────────┘
      │                                       │
      ▼                                       ▼
Selection Context + Question ──────────► LLM Provider
                                              │
                                              ▼
                                          Answer (含引用)
```

### 4.3 论文精讲流程
```
[选择论文+模式] → Paper + ReadingNote → Lecture Agent
                                            │
                  ┌─────────────────────────┼─────────────────────────┐
                  ▼                         ▼                         ▼
             Glossary                   Sections                 Knowledge Base
            (术语表)                   (章节讲解)                  (理论扩展)
```

---

## 五、需求 → 模块映射

| 需求 | 涉及模块 |
|------|---------|
| 1. Windows 客户端 | Tauri Shell, Vue Frontend, FastAPI Backend |
| 2. 定期爬取、分析、评分 | Scheduler, Crawler, Pipeline, Agents, Reporter |
| 3. Agent 自定义 MCP/Skills/知识库 | MCP Manager, Skills Engine, Knowledge Base, Tools Registry |
| 4. 论文精读 | Lecture Agent, PDF Specialist, Knowledge Base |
| 5. PDF 非纯文本分析 | PDF Specialist, LLM Provider (Claude PDF) |
| 6. PDF 选区对话 | Vue Frontend (PDF Chat), PDF Specialist, LLM Provider |

---

## 六、开发优先级

### 已完成 ✅
- Layer 1: Database, Storage, Resilience, Observability
- Layer 2: LLM Provider, Tools Registry (基础), Knowledge Base (基础)
- Layer 3: Agent System, Pipeline Manager, Coordinator, Scheduler
- Layer 4: FastAPI Backend
- Layer 5: Vue Frontend, Tauri Shell (基础)

### 待完善/实现 🔄
1. **MCP Manager** - Agent 自定义 MCP 能力
2. **Skills Engine** - Agent 自定义 Skills
3. **Knowledge Base 集成** - 与 Agent 深度集成
4. **PDF Chat 优化** - 选区问答交互体验
5. **Tauri 打包** - Windows 安装包发布

---

## 七、详细模块设计

### 7.1 Agent 协作系统详细接口

#### 7.1.1 Agent 基类接口
```python
# src/agents/base.py
class BaseAgent(ABC):
    """Agent 基类，定义统一接口"""

    name: str                    # Agent 名称
    description: str             # Agent 描述
    capabilities: list[str]      # 能力列表
    tools: list[Tool]            # 可用工具

    @abstractmethod
    async def process(self, input: AgentInput) -> AgentOutput:
        """处理输入，返回输出"""
        pass

    @abstractmethod
    async def validate_input(self, input: AgentInput) -> bool:
        """验证输入是否有效"""
        pass

    async def use_tool(self, tool_name: str, params: dict) -> ToolResult:
        """调用工具"""
        pass

    async def query_knowledge(self, query: str) -> list[Knowledge]:
        """查询知识库"""
        pass

# Agent 输入输出定义
@dataclass
class AgentInput:
    task_id: str
    task_type: TaskType
    data: dict                   # 具体数据
    context: AgentContext        # 上下文信息
    options: dict                # 执行选项

@dataclass
class AgentOutput:
    task_id: str
    status: OutputStatus         # success | failed | partial
    data: dict                   # 输出数据（符合契约）
    confidence: float            # 置信度 0-1
    metadata: OutputMetadata     # 元数据（耗时、token等）
```

#### 7.1.2 Agent 间消息传递
```python
# src/agents/messaging.py
@dataclass
class AgentMessage:
    """Agent 间消息格式"""
    id: str
    from_agent: str
    to_agent: str
    message_type: MessageType    # request | response | event
    payload: dict                # 消息内容（符合契约）
    timestamp: datetime
    correlation_id: str          # 关联ID，用于追踪

class MessageBus:
    """消息总线，管理 Agent 间通信"""

    async def publish(self, message: AgentMessage) -> None:
        """发布消息"""
        pass

    async def subscribe(self, agent_name: str, handler: Callable) -> None:
        """订阅消息"""
        pass

    async def request(self, message: AgentMessage, timeout: int) -> AgentMessage:
        """请求-响应模式"""
        pass
```

#### 7.1.3 Pipeline 执行流程
```python
# src/services/pipeline.py
class AnalysisPipeline:
    """论文分析流水线"""

    steps = [
        PipelineStep(agent="reader", input_type=Paper, output_type=ReadingNote),
        PipelineStep(agent="analyst", input_type=ReadingNote, output_type=TechnicalAnalysis),
        PipelineStep(agent="critic", input_type=CriticInput, output_type=CriticReport, optional=True),
        PipelineStep(agent="evaluator", input_type=EvaluatorInput, output_type=FinalEvaluation),
    ]

    async def execute(self, paper: Paper, options: PipelineOptions) -> PipelineResult:
        """执行流水线"""
        context = PipelineContext(paper=paper)

        for step in self.steps:
            # 1. 检查是否需要执行（optional step）
            if step.optional and not self._should_execute(step, context):
                continue

            # 2. 准备输入
            step_input = self._prepare_input(step, context)

            # 3. 执行 Agent
            agent = self._get_agent(step.agent)
            output = await agent.process(step_input)

            # 4. 质量门控检查
            if not self._quality_check(output):
                return PipelineResult(status="failed", error="Quality check failed")

            # 5. 更新上下文
            context.update(step.agent, output)

        return PipelineResult(status="success", data=context.to_dict())
```

---

### 7.2 PDF 问答模块详细设计

#### 7.2.1 前端组件架构
```
PDF Chat View
├── PDFViewer (左侧)
│   ├── PDFCanvas           # PDF 渲染画布
│   ├── SelectionOverlay    # 选区高亮层
│   ├── PageNavigator       # 页面导航
│   └── ZoomControl         # 缩放控制
│
├── ChatPanel (右侧)
│   ├── ChatHistory         # 历史消息列表
│   │   ├── UserMessage     # 用户消息（含选区引用）
│   │   └── AssistantMessage # 助手回答（含引用标注）
│   ├── ChatInput           # 输入框
│   │   ├── SelectionContext # 当前选区显示
│   │   └── SendButton      # 发送按钮
│   └── QuickActions        # 快捷操作
│       ├── SummarizeBtn    # 总结选区
│       ├── ExplainBtn      # 解释选区
│       └── TranslateBtn    # 翻译选区
│
└── ContextSidebar (可选)
    ├── SelectionHistory    # 选区历史
    └── RelatedKnowledge    # 相关知识
```

#### 7.2.2 选区数据结构
```typescript
// src/web/frontend/src/types/pdfChat.ts
interface PDFSelection {
  id: string;
  pageNumber: number;
  text: string;                    // 选中的文本
  boundingBox: BoundingBox;        // 位置坐标
  context: {
    before: string;                // 前文
    after: string;                 // 后文
  };
  timestamp: Date;
}

interface BoundingBox {
  x: number;
  y: number;
  width: number;
  height: number;
}

interface ChatMessage {
  id: string;
  role: 'user' | 'assistant';
  content: string;
  selections?: PDFSelection[];      // 关联的选区
  references?: Reference[];         // 引用的文档位置
  timestamp: Date;
}

interface Reference {
  pageNumber: number;
  text: string;
  boundingBox: BoundingBox;
}
```

#### 7.2.3 后端 API 接口
```python
# src/web/chat_routes.py

# POST /api/chat/sessions
# 创建新的问答会话
@router.post("/sessions")
async def create_session(request: CreateSessionRequest):
    """
    Request:
        pdf_path: str          # PDF 文件路径
        pdf_id: str?           # 或论文ID
    Response:
        session_id: str
        document: Document     # 解析后的文档结构
    """

# POST /api/chat/sessions/{session_id}/messages
# 发送问答消息
@router.post("/sessions/{session_id}/messages")
async def send_message(session_id: str, request: SendMessageRequest):
    """
    Request:
        content: str           # 问题内容
        selections: list[Selection]  # 选区列表
    Response:
        message_id: str
        answer: str            # 回答
        references: list[Reference]  # 引用位置
    """

# WebSocket /ws/chat/{session_id}
# 流式响应
@router.websocket("/ws/chat/{session_id}")
async def chat_stream(websocket: WebSocket, session_id: str):
    """
    支持流式返回答案
    Message Format:
        type: 'chunk' | 'reference' | 'done' | 'error'
        data: ...
    """
```

#### 7.2.4 交互流程
```
用户选择PDF文本
       │
       ▼
┌─────────────────────┐
│ SelectionOverlay    │ ← 高亮显示选区
│ 捕获选区信息        │
└──────────┬──────────┘
           │
           ▼
┌─────────────────────┐
│ ChatInput 显示      │ ← 显示选区预览
│ 选区上下文          │
└──────────┬──────────┘
           │
用户输入问题并发送
           │
           ▼
┌─────────────────────┐
│ 构建 Prompt         │
│ - 文档上下文        │
│ - 选区内容          │
│ - 用户问题          │
└──────────┬──────────┘
           │
           ▼
┌─────────────────────┐
│ LLM Provider        │ ← 调用 Claude
│ (支持 PDF 原生)     │
└──────────┬──────────┘
           │
           ▼ (流式返回)
┌─────────────────────┐
│ ChatHistory 显示    │ ← 实时显示回答
│ 回答 + 引用标注     │
└─────────────────────┘
```

---

### 7.3 MCP Manager 详细设计

#### 7.3.1 MCP 配置模型
```python
# src/services/mcp.py
from dataclasses import dataclass
from enum import Enum

class MCPTransport(Enum):
    STDIO = "stdio"
    HTTP = "http"

@dataclass
class MCPServerConfig:
    """MCP Server 配置"""
    name: str                      # 服务名称
    description: str               # 服务描述
    command: str                   # 启动命令
    args: list[str]                # 命令参数
    env: dict[str, str]            # 环境变量
    transport: MCPTransport        # 传输方式
    enabled: bool                  # 是否启用
    timeout: int = 30000           # 超时毫秒

@dataclass
class MCPTool:
    """MCP 工具定义"""
    name: str
    description: str
    input_schema: dict             # JSON Schema
    server_name: str               # 所属服务

@dataclass
class MCPResource:
    """MCP 资源定义"""
    uri: str
    name: str
    description: str
    mime_type: str
    server_name: str
```

#### 7.3.2 MCP Manager 类
```python
# src/services/mcp.py
class MCPManager:
    """MCP 服务管理器"""

    def __init__(self, config_path: str):
        self.config_path = config_path
        self.servers: dict[str, MCPServerConnection] = {}
        self.tools: dict[str, MCPTool] = {}
        self.resources: dict[str, MCPResource] = {}

    async def load_config(self) -> None:
        """加载 MCP 配置"""
        pass

    async def start_server(self, server_name: str) -> None:
        """启动 MCP Server"""
        config = self.get_server_config(server_name)
        connection = MCPServerConnection(config)
        await connection.connect()

        # 发现工具和资源
        tools = await connection.list_tools()
        resources = await connection.list_resources()

        self.servers[server_name] = connection
        for tool in tools:
            self.tools[f"{server_name}/{tool.name}"] = tool
        for resource in resources:
            self.resources[resource.uri] = resource

    async def stop_server(self, server_name: str) -> None:
        """停止 MCP Server"""
        if server_name in self.servers:
            await self.servers[server_name].disconnect()
            del self.servers[server_name]

    async def call_tool(self, tool_name: str, arguments: dict) -> ToolResult:
        """调用 MCP 工具"""
        tool = self.tools.get(tool_name)
        if not tool:
            raise ToolNotFoundError(tool_name)

        connection = self.servers.get(tool.server_name)
        return await connection.call_tool(tool.name, arguments)

    async def read_resource(self, uri: str) -> ResourceContent:
        """读取 MCP 资源"""
        resource = self.resources.get(uri)
        if not resource:
            raise ResourceNotFoundError(uri)

        connection = self.servers.get(resource.server_name)
        return await connection.read_resource(uri)

    def list_available_tools(self) -> list[MCPTool]:
        """列出所有可用工具"""
        return list(self.tools.values())

    def list_available_resources(self) -> list[MCPResource]:
        """列出所有可用资源"""
        return list(self.resources.values())
```

#### 7.3.3 MCP 配置文件格式
```json
// data/mcp_config.json
{
  "servers": [
    {
      "name": "filesystem",
      "description": "文件系统访问",
      "command": "npx",
      "args": ["-y", "@modelcontextprotocol/server-filesystem", "/path/to/allowed"],
      "transport": "stdio",
      "enabled": true
    },
    {
      "name": "web-search",
      "description": "网络搜索",
      "command": "npx",
      "args": ["-y", "@anthropic/mcp-server-brave-search"],
      "env": {
        "BRAVE_API_KEY": "${BRAVE_API_KEY}"
      },
      "transport": "stdio",
      "enabled": false
    },
    {
      "name": "arxiv",
      "description": "arXiv 论文搜索",
      "command": "python",
      "args": ["-m", "paperagent.mcp.arxiv_server"],
      "transport": "stdio",
      "enabled": true
    }
  ]
}
```

#### 7.3.4 前端 MCP 配置 UI
```
Settings View → MCP 配置 Tab
├── ServerList
│   ├── ServerCard (foreach server)
│   │   ├── Name + Description
│   │   ├── Status Indicator (running/stopped)
│   │   ├── Enable/Disable Toggle
│   │   └── Actions (Edit/Delete/Test)
│   └── AddServerButton
│
├── ToolsPanel
│   └── ToolList (只读展示)
│       ├── ToolCard
│       │   ├── Name + Description
│       │   ├── Input Schema 预览
│       │   └── Server 来源
│       └── ...
│
└── ResourcesPanel
    └── ResourceList (只读展示)
```

---

### 7.4 Skills Engine 详细设计

#### 7.4.1 Skill 定义格式
```python
# src/services/skills.py
from dataclasses import dataclass
from enum import Enum

class StepType(Enum):
    AGENT = "agent"          # 调用 Agent
    TOOL = "tool"            # 调用工具
    CONDITION = "condition"  # 条件判断
    PARALLEL = "parallel"    # 并行执行
    LOOP = "loop"            # 循环执行

@dataclass
class SkillStep:
    """技能步骤"""
    id: str
    type: StepType
    config: dict             # 步骤配置
    next: str | list[str]    # 下一步ID
    on_error: str            # 错误处理步骤

@dataclass
class SkillDefinition:
    """技能定义"""
    name: str
    description: str
    version: str
    inputs: dict             # 输入参数 JSON Schema
    outputs: dict            # 输出参数 JSON Schema
    steps: list[SkillStep]   # 执行步骤
    metadata: dict           # 元数据
```

#### 7.4.2 内置 Skills 示例
```yaml
# skills/quick_analysis.yaml
name: quick_analysis
description: 快速分析论文，提取关键信息
version: "1.0"

inputs:
  paper_id:
    type: string
    description: 论文ID

outputs:
  summary:
    type: string
    description: 论文摘要
  score:
    type: number
    description: 初步评分

steps:
  - id: fetch_paper
    type: tool
    config:
      tool: storage/get_paper
      params:
        id: "${inputs.paper_id}"
    next: read_paper

  - id: read_paper
    type: agent
    config:
      agent: reader
      mode: quick
    next: analyze

  - id: analyze
    type: agent
    config:
      agent: analyst
      mode: quick
    next: output

  - id: output
    type: tool
    config:
      tool: internal/format_output
      params:
        template: quick_analysis
```

```yaml
# skills/deep_comparison.yaml
name: deep_comparison
description: 深度对比多篇论文
version: "1.0"

inputs:
  paper_ids:
    type: array
    items:
      type: string
    description: 论文ID列表
  aspects:
    type: array
    items:
      type: string
    description: 对比维度

steps:
  - id: fetch_papers
    type: parallel
    config:
      foreach: "${inputs.paper_ids}"
      step:
        type: tool
        config:
          tool: storage/get_paper
          params:
            id: "${item}"
    next: analyze_each

  - id: analyze_each
    type: parallel
    config:
      foreach: "${steps.fetch_papers.results}"
      step:
        type: agent
        config:
          agent: reader
          mode: detailed
    next: compare

  - id: compare
    type: agent
    config:
      agent: analyst
      task: comparison
      params:
        aspects: "${inputs.aspects}"
    next: generate_report

  - id: generate_report
    type: agent
    config:
      agent: reporter
      template: comparison_report
```

#### 7.4.3 Skills Engine 类
```python
# src/services/skills.py
class SkillsEngine:
    """技能执行引擎"""

    def __init__(self, skills_dir: str):
        self.skills_dir = skills_dir
        self.skills: dict[str, SkillDefinition] = {}
        self.agent_registry: AgentRegistry = None
        self.tool_registry: ToolRegistry = None

    async def load_skills(self) -> None:
        """加载所有技能定义"""
        for file in Path(self.skills_dir).glob("*.yaml"):
            skill = self._parse_skill(file)
            self.skills[skill.name] = skill

    async def execute(
        self,
        skill_name: str,
        inputs: dict,
        context: ExecutionContext
    ) -> SkillResult:
        """执行技能"""
        skill = self.skills.get(skill_name)
        if not skill:
            raise SkillNotFoundError(skill_name)

        # 验证输入
        self._validate_inputs(skill, inputs)

        # 创建执行上下文
        exec_ctx = SkillExecutionContext(
            skill=skill,
            inputs=inputs,
            context=context
        )

        # 执行步骤
        current_step = skill.steps[0]
        while current_step:
            result = await self._execute_step(current_step, exec_ctx)
            exec_ctx.step_results[current_step.id] = result

            if result.status == "error":
                current_step = self._get_step(skill, current_step.on_error)
            else:
                current_step = self._get_next_step(skill, current_step, result)

        return SkillResult(
            skill_name=skill_name,
            outputs=exec_ctx.get_outputs(),
            status="success"
        )

    async def _execute_step(
        self,
        step: SkillStep,
        ctx: SkillExecutionContext
    ) -> StepResult:
        """执行单个步骤"""
        match step.type:
            case StepType.AGENT:
                return await self._execute_agent_step(step, ctx)
            case StepType.TOOL:
                return await self._execute_tool_step(step, ctx)
            case StepType.CONDITION:
                return await self._execute_condition_step(step, ctx)
            case StepType.PARALLEL:
                return await self._execute_parallel_step(step, ctx)
            case StepType.LOOP:
                return await self._execute_loop_step(step, ctx)
```

#### 7.4.4 前端 Skills 配置 UI
```
Settings View → Skills 配置 Tab
├── SkillList
│   ├── SkillCard (foreach skill)
│   │   ├── Name + Description
│   │   ├── Version
│   │   ├── Input/Output Schema 预览
│   │   └── Actions (View/Edit/Delete/Test)
│   └── CreateSkillButton
│
├── SkillEditor (Modal/Page)
│   ├── BasicInfo (name, description, version)
│   ├── InputsEditor (JSON Schema Editor)
│   ├── OutputsEditor (JSON Schema Editor)
│   └── StepsEditor
│       ├── StepList (拖拽排序)
│       ├── StepCard
│       │   ├── Type Selector
│       │   ├── Config Editor
│       │   └── Connection Lines
│       └── AddStepButton
│
└── SkillTester
    ├── InputForm (根据 Schema 生成)
    ├── ExecuteButton
    └── ResultViewer
```

---

### 7.5 知识库集成详细设计

#### 7.5.1 知识库数据模型
```python
# src/models/knowledge.py
from dataclasses import dataclass
from enum import Enum
from datetime import datetime

class KnowledgeType(Enum):
    SOTA = "sota"              # SOTA 信息
    TERM = "term"              # 术语定义
    CONCEPT = "concept"        # 概念解释
    PREFERENCE = "preference"  # 用户偏好
    NOTE = "note"              # 笔记
    PATTERN = "pattern"        # 分析模式

@dataclass
class KnowledgeItem:
    """知识项"""
    id: str
    type: KnowledgeType
    topic: str                 # 主题/领域
    title: str
    content: str               # 主要内容
    metadata: dict             # 元数据
    source: KnowledgeSource    # 来源
    embedding: list[float]     # 向量嵌入
    created_at: datetime
    updated_at: datetime

@dataclass
class KnowledgeSource:
    """知识来源"""
    type: str                  # paper | user | system
    paper_id: str | None       # 关联论文
    agent_id: str | None       # 提取的Agent

@dataclass
class KnowledgeQuery:
    """知识查询"""
    query: str                 # 查询文本
    types: list[KnowledgeType] # 过滤类型
    topics: list[str]          # 过滤主题
    limit: int = 10
    min_relevance: float = 0.5
```

#### 7.5.2 知识库服务
```python
# src/services/knowledge.py
class KnowledgeService:
    """知识库服务"""

    def __init__(self, db: Database, embedding_model: EmbeddingModel):
        self.db = db
        self.embedding_model = embedding_model

    async def add(self, item: KnowledgeItem) -> str:
        """添加知识项"""
        # 生成嵌入向量
        item.embedding = await self.embedding_model.embed(
            f"{item.title} {item.content}"
        )
        # 保存到数据库
        return await self.db.insert_knowledge(item)

    async def search(self, query: KnowledgeQuery) -> list[KnowledgeItem]:
        """搜索知识"""
        # 1. 语义搜索
        query_embedding = await self.embedding_model.embed(query.query)
        semantic_results = await self.db.vector_search(
            query_embedding,
            limit=query.limit * 2
        )

        # 2. 关键词搜索
        keyword_results = await self.db.keyword_search(
            query.query,
            types=query.types,
            topics=query.topics
        )

        # 3. 混合排序
        combined = self._merge_results(semantic_results, keyword_results)

        # 4. 过滤和排序
        filtered = [r for r in combined if r.relevance >= query.min_relevance]
        return filtered[:query.limit]

    async def extract_from_paper(self, paper: Paper, analysis: dict) -> list[KnowledgeItem]:
        """从论文分析中提取知识"""
        items = []

        # 提取术语
        for term in analysis.get("glossary", []):
            items.append(KnowledgeItem(
                type=KnowledgeType.TERM,
                topic=paper.primary_topic,
                title=term["term"],
                content=term["definition"],
                source=KnowledgeSource(type="paper", paper_id=paper.id)
            ))

        # 提取方法
        for method in analysis.get("methods", []):
            items.append(KnowledgeItem(
                type=KnowledgeType.CONCEPT,
                topic=paper.primary_topic,
                title=method["name"],
                content=method["description"],
                source=KnowledgeSource(type="paper", paper_id=paper.id)
            ))

        return items
```

#### 7.5.3 Agent 知识库集成
```python
# src/agents/base.py (扩展)
class KnowledgeAwareAgent(BaseAgent):
    """支持知识库的 Agent 基类"""

    def __init__(self, knowledge_service: KnowledgeService):
        super().__init__()
        self.knowledge = knowledge_service

    async def get_relevant_knowledge(
        self,
        context: str,
        types: list[KnowledgeType] = None
    ) -> list[KnowledgeItem]:
        """获取相关知识"""
        return await self.knowledge.search(KnowledgeQuery(
            query=context,
            types=types or [],
            limit=5
        ))

    async def process_with_knowledge(self, input: AgentInput) -> AgentOutput:
        """带知识增强的处理"""
        # 1. 获取相关知识
        knowledge = await self.get_relevant_knowledge(
            context=input.data.get("abstract", ""),
            types=[KnowledgeType.SOTA, KnowledgeType.CONCEPT]
        )

        # 2. 将知识注入上下文
        input.context.knowledge = knowledge

        # 3. 执行处理
        output = await self.process(input)

        # 4. 提取新知识
        new_knowledge = await self._extract_knowledge(input, output)
        for item in new_knowledge:
            await self.knowledge.add(item)

        return output
```

#### 7.5.4 知识库 UI 设计
```
Knowledge View
├── SearchBar
│   ├── QueryInput
│   ├── TypeFilter (多选)
│   └── TopicFilter (多选)
│
├── KnowledgeList
│   ├── KnowledgeCard (foreach item)
│   │   ├── Type Badge
│   │   ├── Title
│   │   ├── Content Preview
│   │   ├── Topic Tags
│   │   ├── Source Link (论文链接)
│   │   └── Actions (View/Edit/Delete)
│   └── Pagination
│
├── KnowledgeDetail (Modal)
│   ├── FullContent
│   ├── Metadata
│   ├── RelatedPapers
│   └── EditForm
│
└── AddKnowledge (Modal)
    ├── TypeSelector
    ├── TopicInput
    ├── TitleInput
    ├── ContentEditor (Markdown)
    └── SaveButton
```

---

### 7.6 Windows 打包发布流程

#### 7.6.1 Tauri 打包配置
```json
// src-tauri/tauri.conf.json
{
  "productName": "PaperAgent",
  "version": "1.0.0",
  "identifier": "com.paperagent.app",
  "build": {
    "beforeBuildCommand": "npm run build",
    "beforeDevCommand": "npm run dev",
    "devUrl": "http://localhost:5173",
    "frontendDist": "../src/web/frontend/dist"
  },
  "bundle": {
    "active": true,
    "targets": ["msi", "nsis"],
    "icon": ["icons/icon.ico"],
    "resources": ["resources/*"],
    "windows": {
      "certificateThumbprint": null,
      "digestAlgorithm": "sha256",
      "timestampUrl": "http://timestamp.digicert.com",
      "wix": {
        "language": ["zh-CN", "en-US"]
      },
      "nsis": {
        "installerIcon": "icons/icon.ico",
        "headerImage": "icons/header.bmp",
        "sidebarImage": "icons/sidebar.bmp",
        "license": "LICENSE.txt",
        "installMode": "currentUser"
      }
    }
  },
  "plugins": {
    "updater": {
      "active": true,
      "endpoints": ["https://releases.paperagent.com/{{target}}/{{current_version}}"],
      "dialog": true,
      "pubkey": "..."
    }
  }
}
```

#### 7.6.2 打包脚本
```powershell
# scripts/build.ps1
param(
    [string]$Version = "1.0.0",
    [switch]$Release
)

# 1. 设置版本号
$cargoToml = Get-Content "src-tauri/Cargo.toml"
$cargoToml = $cargoToml -replace 'version = ".*"', "version = `"$Version`""
Set-Content "src-tauri/Cargo.toml" $cargoToml

# 2. 构建前端
Set-Location "src/web/frontend"
npm ci
npm run build
Set-Location "../../.."

# 3. 构建 Tauri
Set-Location "src-tauri"
if ($Release) {
    cargo tauri build --release
} else {
    cargo tauri build
}
Set-Location ".."

# 4. 输出产物路径
$outputDir = "src-tauri/target/release/bundle"
Write-Host "Build completed!"
Write-Host "MSI: $outputDir/msi/PaperAgent_${Version}_x64.msi"
Write-Host "NSIS: $outputDir/nsis/PaperAgent_${Version}_x64-setup.exe"
```

#### 7.6.3 CI/CD 配置
```yaml
# .github/workflows/release.yml
name: Release

on:
  push:
    tags:
      - 'v*'

jobs:
  build-windows:
    runs-on: windows-latest
    steps:
      - uses: actions/checkout@v4

      - name: Setup Node.js
        uses: actions/setup-node@v4
        with:
          node-version: '20'

      - name: Setup Rust
        uses: dtolnay/rust-toolchain@stable

      - name: Setup Python
        uses: actions/setup-python@v5
        with:
          python-version: '3.11'

      - name: Install frontend dependencies
        run: |
          cd src/web/frontend
          npm ci

      - name: Build frontend
        run: |
          cd src/web/frontend
          npm run build

      - name: Build Tauri
        uses: tauri-apps/tauri-action@v0
        env:
          GITHUB_TOKEN: ${{ secrets.GITHUB_TOKEN }}
        with:
          tagName: ${{ github.ref_name }}
          releaseName: 'PaperAgent ${{ github.ref_name }}'
          releaseBody: 'See the assets to download this version and install.'
          releaseDraft: true
          prerelease: false
```

#### 7.6.4 发布检查清单
```markdown
## 发布前检查清单

### 代码质量
- [ ] 所有测试通过
- [ ] 无 ESLint/Pylint 错误
- [ ] 代码已 review

### 功能验证
- [ ] 核心功能正常
  - [ ] 论文爬取
  - [ ] 论文分析
  - [ ] PDF 问答
  - [ ] 报告生成
- [ ] 设置页面正常
- [ ] 系统托盘正常
- [ ] 开机自启动正常

### 安装测试
- [ ] 全新安装测试
- [ ] 升级安装测试
- [ ] 卸载测试
- [ ] 不同 Windows 版本测试
  - [ ] Windows 10
  - [ ] Windows 11

### 文档
- [ ] 更新版本号
- [ ] 更新 CHANGELOG
- [ ] 更新用户手册

### 发布
- [ ] 创建 Git Tag
- [ ] 上传安装包
- [ ] 更新下载链接
- [ ] 发布公告
```

---

## 八、实施计划

### Phase 1: 核心体验优化 (1-2周)
1. **PDF 问答优化**
   - 完善选区交互组件
   - 实现流式响应
   - 添加引用标注

2. **Tauri 稳定性**
   - 完善后端健康检查
   - 优化启动流程

### Phase 2: Agent 能力增强 (2-3周)
3. **MCP Manager**
   - 实现 MCP 配置管理
   - 实现 MCP 工具调用
   - 添加配置 UI

4. **Skills Engine**
   - 实现 Skill 定义解析
   - 实现 Skill 执行引擎
   - 添加内置 Skills

### Phase 3: 知识库集成 (1-2周)
5. **知识库服务**
   - 实现知识提取
   - 实现知识检索
   - Agent 集成

6. **知识库 UI**
   - 知识浏览
   - 知识编辑
   - 知识搜索

### Phase 4: 发布准备 (1周)
7. **打包配置**
   - 完善 Tauri 配置
   - 设置 CI/CD
   - 编写发布脚本

8. **测试和文档**
   - 功能测试
   - 安装测试
   - 用户文档

---

## 九、技术决策

| 决策项 | 选择 | 理由 |
|--------|------|------|
| PDF 渲染 | PDF.js | 成熟稳定，支持选区 |
| MCP 通信 | stdio | 官方推荐，简单可靠 |
| Skill 格式 | YAML | 可读性好，易于编辑 |
| 知识库存储 | SQLite + 向量 | 轻量，支持语义搜索 |
| 打包格式 | MSI + NSIS | 覆盖企业和个人用户 |
| 自动更新 | Tauri Updater | 内置支持，安全可靠 |
