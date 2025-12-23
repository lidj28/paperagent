# PaperAgent 多Agent协作系统 - 深度架构设计

## 设计理念

借鉴真实世界的 **学术研究团队** 和 **智库组织** 模式，构建一个具有：
- **专业分工**：每个Agent专注于特定职能
- **协作对话**：Agent之间可以讨论、质疑、补充
- **质量把控**：多层审核与反馈机制
- **持续学习**：从用户反馈中优化

---

## 一、Agent角色体系（5层15角色）

### 第一层：指挥中枢

#### 1. Director（总监）
```
职责：全局决策与资源调配
- 接收用户指令，分解为子任务
- 根据任务紧急度和复杂度分配资源
- 监控整体进度，处理异常升级
- 最终报告的审批发布

类比：研究所所长
```

#### 2. Coordinator（协调员）
```
职责：日常任务调度与Agent协调
- 管理任务队列和优先级
- 协调Agent之间的信息传递
- 处理任务依赖和并行执行
- 监控Agent健康状态

类比：项目经理
```

---

### 第二层：信息采集

#### 3. Scout（侦察员）
```
职责：发现和追踪论文源
- 监控各大论文平台的更新
- 发现新的论文源和数据渠道
- 初步过滤垃圾和重复内容
- 标记高优先级目标（热门/突破性）

数据源：
├── arXiv (cs.AI, cs.LG, cs.CL, cs.CV, cs.NE)
├── Semantic Scholar
├── Papers With Code
├── HuggingFace Daily Papers
├── DBLP
├── Google Scholar
├── OpenReview (顶会投稿)
└── ACL Anthology, NeurIPS, ICML, ICLR...

类比：情报侦察兵
```

#### 4. Collector（采集员）
```
职责：获取论文完整信息
- 下载论文元数据（标题、作者、摘要）
- 获取PDF全文（如可用）
- 收集引用关系和相关论文
- 获取代码仓库、数据集链接
- 抓取社区讨论（Twitter/X、Reddit）

类比：资料收集员
```

#### 5. Archivist（档案管理员）
```
职责：数据存储与去重
- 论文去重和版本管理
- 建立索引和检索系统
- 管理历史数据和趋势数据
- 数据备份和完整性校验

类比：图书管理员
```

---

### 第三层：深度分析

#### 6. Reader（阅读专家）
```
职责：深度阅读和信息提取
- 阅读摘要和核心章节
- 提取关键信息：
  ├── 研究问题（解决什么问题）
  ├── 方法创新（怎么解决的）
  ├── 实验设计（如何验证的）
  ├── 核心结果（效果如何）
  └── 局限性（存在什么问题）
- 生成结构化阅读笔记

类比：研究助理
```

#### 7. Analyst（技术分析师）
```
职责：技术深度分析
- 分析方法论的技术细节
- 评估技术可行性和创新程度
- 识别核心算法和关键技术
- 与现有方法进行技术对比
- 分析潜在的工程应用价值

输出：技术分析报告
类比：技术专家
```

#### 8. Critic（评论家）⭐ 关键角色
```
职责：批判性评估
- 质疑论文的假设是否合理
- 检验实验设计是否严谨
- 评估结论是否过度声称
- 识别潜在的问题和漏洞：
  ├── 数据泄露风险
  ├── 基线对比是否公平
  ├── 消融实验是否充分
  ├── 可复现性问题
  └── 伦理和偏见问题
- 与Reader/Analyst进行"辩论"

核心价值：防止盲目追捧，提供客观视角
类比：审稿人/评论家
```

#### 9. Connector（关联分析师）
```
职责：建立知识关联
- 识别论文之间的引用关系
- 发现研究脉络和演进路径
- 关联相似/竞争方法
- 识别同一问题的不同解法
- 构建领域知识图谱

类比：学术社交网络分析师
```

---

### 第四层：洞察生成

#### 10. Trend Watcher（趋势观察者）
```
职责：识别研究趋势
- 统计热门关键词和主题变化
- 识别新兴研究方向
- 发现即将"爆发"的领域
- 追踪大厂和顶级实验室动向
- 生成趋势预测报告

输出：
├── 本周热点
├── 月度趋势
├── 新兴方向预警
└── 领域热度图

类比：行业分析师
```

#### 11. Evaluator（价值评估师）
```
职责：论文价值排序
评估维度：
├── 创新性（0-10）：方法是否新颖
├── 影响力（0-10）：潜在引用和应用
├── 可靠性（0-10）：实验是否扎实
├── 实用性（0-10）：能否落地应用
├── 时效性（0-10）：是否紧跟前沿
└── 综合推荐指数

结合Critic的批评意见调整评分
类比：投资分析师
```

#### 12. Synthesizer（综合分析师）
```
职责：跨论文综合分析
- 同一主题多篇论文的对比分析
- 识别共识和争议点
- 综合多方观点形成全局视角
- 生成领域综述式报告

类比：综述论文作者
```

---

### 第五层：输出传播

#### 13. Writer（写作专家）
```
职责：撰写报告
报告类型：
├── 单篇论文速读（1分钟了解）
├── 每日简报（今日值得关注）
├── 周报（本周重要进展）
├── 月报（月度趋势总结）
├── 专题报告（某个方向深度分析）
└── 年度回顾（年度重大突破）

风格适配：
├── 技术详细版（给研究者）
├── 精简摘要版（给管理者）
└── 科普解读版（给非专业人士）

类比：科技记者
```

#### 14. Editor（编辑）
```
职责：内容质量把控
- 审核报告的准确性
- 检查逻辑连贯性
- 优化表达和排版
- 确保术语一致性
- 与Writer协作修改

类比：编辑审稿人
```

#### 15. Publisher（发布专员）
```
职责：多渠道分发
输出渠道：
├── Markdown文件
├── HTML网页
├── PDF报告
├── 邮件推送
├── Webhook（飞书/Slack/Discord）
├── RSS订阅
└── Windows桌面通知

类比：媒体运营
```

---

## 二、协作模式设计

### 2.1 流水线模式（Pipeline）
```
标准处理流程：

Scout → Collector → Archivist → Reader → Analyst
                                    ↓
                               [并行分析]
                          ↙     ↓      ↘
                    Critic  Connector  Evaluator
                          ↘     ↓      ↙
                            Synthesizer
                                ↓
                        Trend Watcher
                                ↓
                             Writer → Editor → Publisher
```

### 2.2 讨论模式（Discussion）
```
用于有争议或复杂论文的深度分析：

           ┌─────────────────────────────┐
           │      Discussion Room        │
           │   ┌─────┐                   │
           │   │Topic│ 某篇争议性论文      │
           │   └─────┘                   │
           │                             │
           │  Reader: "这篇论文提出了..."  │
           │  Analyst: "技术上看..."      │
           │  Critic: "但我认为有问题..." │
           │  Analyst: "你说得有道理..."   │
           │  Synthesizer: [总结共识]     │
           │                             │
           │  → 最终形成多角度分析报告     │
           └─────────────────────────────┘

实现机制：
- 基于消息队列的多轮对话
- 每个Agent可以"@"其他Agent发起讨论
- Coordinator监控讨论进度，必要时介入
- 设置最大讨论轮次，防止无限循环
```

### 2.3 评审模式（Review）
```
模拟学术同行评审：

              提交
    Reader ─────────→ ┌──────────────┐
                      │ Review Board │
                      │              │
                      │  Critic #1   │ → 给出评审意见
                      │  Critic #2   │ → 独立评审
                      │  Analyst     │ → 技术复核
                      │              │
                      └──────┬───────┘
                             │
                    ┌────────┴────────┐
                    │                 │
                    ▼                 ▼
              [接受/推荐]         [需修订]
                    │                 │
                    ▼                 ▼
              → 高分论文         → 普通论文
```

### 2.4 投票模式（Voting）
```
用于决策和排序：

场景：选出本周最值得关注的10篇论文

Evaluator: "根据综合评分，我推荐这20篇..."
Critic: "其中5篇有明显问题，建议排除..."
Trend Watcher: "这3篇虽然评分不高，但代表新趋势..."
Reader: "从可读性角度，这些更适合推荐..."

→ 加权投票
→ Coordinator汇总
→ Director最终确认
```

---

## 三、Agent通信协议

### 3.1 消息格式
```python
class AgentMessage:
    id: str                    # 消息唯一ID
    from_agent: str            # 发送者
    to_agent: str | List[str]  # 接收者（可广播）
    message_type: MessageType  # 消息类型
    content: dict              # 消息内容
    context: dict              # 上下文信息
    priority: int              # 优先级
    timestamp: datetime
    reply_to: Optional[str]    # 回复哪条消息

class MessageType(Enum):
    TASK_ASSIGN = "task_assign"      # 任务分配
    TASK_RESULT = "task_result"      # 任务结果
    QUESTION = "question"             # 提问
    ANSWER = "answer"                 # 回答
    OPINION = "opinion"               # 发表观点
    CHALLENGE = "challenge"           # 质疑
    AGREEMENT = "agreement"           # 同意
    SUMMARY = "summary"               # 总结
    BROADCAST = "broadcast"           # 广播通知
```

### 3.2 通信拓扑
```
                    ┌───────────┐
                    │ Director  │
                    └─────┬─────┘
                          │ 决策指令
                    ┌─────┴─────┐
                    │Coordinator│
                    └─────┬─────┘
                          │ 任务调度
        ┌─────────────────┼─────────────────┐
        │                 │                 │
   ┌────┴────┐      ┌────┴────┐      ┌────┴────┐
   │采集层   │      │分析层   │      │输出层   │
   │Agents   │ ←──→ │Agents   │ ←──→ │Agents   │
   └─────────┘  P2P └─────────┘  P2P └─────────┘

层内：P2P直接通信
层间：通过Coordinator转发
```

---

## 四、质量控制机制

### 4.1 多级审核
```
Level 1: 自动校验
├── 数据完整性检查
├── 格式规范检查
└── 重复内容检测

Level 2: Critic评审
├── 论文质量评估
├── 分析合理性检查
└── 标记存疑内容

Level 3: Editor审核
├── 报告准确性
├── 表达清晰度
└── 逻辑一致性

Level 4: Director抽检
├── 随机抽查
├── 用户反馈触发
└── 重要报告审批
```

### 4.2 置信度标注
```python
class AnalysisResult:
    content: str
    confidence: float      # 0.0-1.0
    uncertainty_reason: Optional[str]
    needs_human_review: bool

# 低置信度内容会被标记，提醒用户谨慎参考
```

### 4.3 反馈学习
```
用户反馈 → Feedback Collector → 分析反馈模式
                                     │
         ┌───────────────────────────┤
         ▼                           ▼
    调整Agent参数              更新评估标准
    （如Critic的严格度）       （如Evaluator的权重）
```

---

## 五、Agent实现策略

### 5.1 LLM调用策略
```
不同Agent使用不同的模型/参数：

高精度任务（使用claude-sonnet-4-20250514 + 详细prompt）：
├── Reader（需要准确理解）
├── Analyst（需要技术深度）
├── Critic（需要批判思维）
└── Writer（需要表达质量）

标准任务（使用claude-sonnet-4-20250514 + 标准prompt）：
├── Connector（关联分析）
├── Evaluator（评分）
├── Synthesizer（综合）
└── Editor（润色）

轻量任务（使用haiku/规则引擎）：
├── Scout（信息过滤）
├── Collector（数据获取）
├── Archivist（数据管理）
└── Publisher（格式转换）
```

### 5.2 Prompt工程
```python
# 每个Agent都有专门的System Prompt定义其角色
CRITIC_SYSTEM_PROMPT = """
你是一位严谨的学术评论家(Critic Agent)。

## 你的职责
对论文进行批判性分析，识别潜在问题和不足。

## 评估维度
1. 假设合理性：论文的前提假设是否站得住脚？
2. 实验严谨性：实验设计是否有漏洞？基线对比是否公平？
3. 结论可靠性：结论是否被数据充分支持？是否存在过度声称？
4. 可复现性：方法描述是否足够详细？是否提供代码和数据？
5. 伦理问题：是否存在偏见、隐私、安全等问题？

## 输出要求
- 客观公正，有理有据
- 指出问题的同时也承认优点
- 给出具体的证据和理由
- 使用 ⚠️ 标记重要问题
- 使用 ❓ 标记存疑之处

## 你不应该
- 无端否定或恶意批评
- 仅因论文来源而产生偏见
- 忽略论文的创新贡献
"""
```

### 5.3 状态管理
```python
class AgentState(Enum):
    IDLE = "idle"           # 空闲
    WORKING = "working"     # 工作中
    WAITING = "waiting"     # 等待其他Agent
    DISCUSSING = "discussing"  # 讨论中
    ERROR = "error"         # 错误状态

class Agent:
    id: str
    role: str
    state: AgentState
    current_task: Optional[Task]
    message_queue: Queue
    memory: AgentMemory      # 短期+长期记忆
```

---

## 六、完整工作流示例

### 每日论文追踪流程
```
08:00 定时触发
      │
      ▼
┌─────────────────────────────────────────────────────────────┐
│ Phase 1: 信息采集 (并行)                                      │
│                                                              │
│  Scout.scan_all_sources()                                    │
│       │                                                      │
│       ├─→ arXiv: 发现45篇新论文                               │
│       ├─→ Semantic Scholar: 32篇                             │
│       ├─→ HuggingFace: 12篇                                  │
│       └─→ Papers With Code: 28篇                             │
│                                                              │
│  → 去重后: 78篇待处理                                         │
│                                                              │
│  Collector.fetch_details(78_papers)                          │
│  Archivist.store_and_index()                                 │
└─────────────────────────────────────────────────────────────┘
      │
      ▼
┌─────────────────────────────────────────────────────────────┐
│ Phase 2: 快速筛选                                            │
│                                                              │
│  Reader.quick_scan(78_papers)                                │
│       │                                                      │
│       ├─→ 高相关(AI核心): 35篇                                │
│       ├─→ 中相关: 28篇                                       │
│       └─→ 低相关: 15篇 (存档，不深入分析)                      │
└─────────────────────────────────────────────────────────────┘
      │
      ▼
┌─────────────────────────────────────────────────────────────┐
│ Phase 3: 深度分析 (35篇高相关论文)                             │
│                                                              │
│  并行执行:                                                    │
│  ├─→ Reader.deep_read() → 结构化笔记                          │
│  ├─→ Analyst.technical_analysis() → 技术报告                  │
│  └─→ Connector.find_relations() → 关联图谱                    │
│                                                              │
│  然后:                                                        │
│  ├─→ Critic.review(top_10_papers) → 批评意见                  │
│  └─→ Evaluator.score(all_35) → 评分排序                       │
└─────────────────────────────────────────────────────────────┘
      │
      ▼
┌─────────────────────────────────────────────────────────────┐
│ Phase 4: 洞察生成                                            │
│                                                              │
│  Trend_Watcher.analyze_trends()                              │
│       │                                                      │
│       └─→ "本周LLM Agent相关论文激增50%..."                   │
│                                                              │
│  Synthesizer.cross_paper_analysis()                          │
│       │                                                      │
│       └─→ "3篇论文都在探索类似方向，但方法不同..."             │
└─────────────────────────────────────────────────────────────┘
      │
      ▼
┌─────────────────────────────────────────────────────────────┐
│ Phase 5: 报告生成                                            │
│                                                              │
│  Writer.generate_daily_report()                              │
│       │                                                      │
│       ├─→ 今日必读 (Top 5)                                   │
│       ├─→ 值得关注 (6-15)                                    │
│       ├─→ 趋势洞察                                           │
│       └─→ 领域动态                                           │
│                                                              │
│  Editor.review_and_polish()                                  │
│  Director.approve() (自动/人工)                               │
└─────────────────────────────────────────────────────────────┘
      │
      ▼
┌─────────────────────────────────────────────────────────────┐
│ Phase 6: 发布                                                │
│                                                              │
│  Publisher.distribute()                                      │
│       │                                                      │
│       ├─→ 保存 Markdown 到 /reports/daily/2024-01-15.md      │
│       ├─→ 生成 HTML 页面                                     │
│       ├─→ 发送邮件摘要                                       │
│       └─→ Windows桌面通知                                    │
└─────────────────────────────────────────────────────────────┘
```

---

## 七、扩展能力

### 7.1 用户交互
```
用户可以：
├── 自定义关注领域和关键词
├── 调整各Agent的"性格"（如Critic的严格程度）
├── 对论文进行标记（收藏/忽略/已读）
├── 与系统对话，深入询问某篇论文
└── 提供反馈，优化推荐
```

### 7.2 知识积累
```
Memory Agent管理：
├── 短期记忆：当前会话上下文
├── 工作记忆：正在处理的任务状态
├── 长期记忆：
│   ├── 用户偏好模型
│   ├── 领域知识图谱
│   ├── 历史论文数据库
│   └── 评估标准校准数据
```

### 7.3 未来扩展
```
可选增强功能：
├── 论文代码复现验证
├── 自动生成阅读笔记卡片
├── 与Zotero/EndNote集成
├── 论文推荐（协同过滤）
└── 研究方向规划建议
```

---

## 九、PDF全文分析系统（核心功能）

### 9.1 架构概述

```
┌─────────────────────────────────────────────────────────────┐
│                    PDF Analysis Pipeline                     │
└─────────────────────────────────────────────────────────────┘
                              │
        ┌─────────────────────┼─────────────────────┐
        ▼                     ▼                     ▼
┌───────────────┐    ┌───────────────┐    ┌───────────────┐
│  PDF Fetcher  │    │  PDF Parser   │    │ PDF Analyzer  │
│  (下载管理)    │ →  │  (内容提取)    │ →  │ (深度分析)    │
└───────────────┘    └───────────────┘    └───────────────┘
                              │
              ┌───────────────┼───────────────┐
              ▼               ▼               ▼
        ┌──────────┐   ┌──────────┐   ┌──────────┐
        │ 文本内容  │   │ 图表识别  │   │ 公式提取  │
        └──────────┘   └──────────┘   └──────────┘
```

### 9.2 新增Agent：PDF Specialist（PDF专家）

```python
"""
PDF Specialist Agent - PDF全文分析专家

职责：
1. 管理PDF的下载、缓存和存储
2. 解析PDF提取结构化内容
3. 协调深度分析任务
4. 处理长文档的分块策略
"""

class PDFSpecialist(Agent):
    """PDF分析专家Agent"""

    capabilities = [
        "pdf_download",      # PDF下载
        "pdf_parse",         # PDF解析
        "content_extract",   # 内容提取
        "figure_analysis",   # 图表分析
        "formula_extract",   # 公式提取
        "chunk_management",  # 分块管理
    ]
```

### 9.3 PDF处理流程

```
┌─────────────────────────────────────────────────────────────┐
│ Step 1: PDF获取与验证                                        │
├─────────────────────────────────────────────────────────────┤
│                                                              │
│  Collector发现论文 → 检查PDF可用性                            │
│       │                                                      │
│       ├─→ arXiv: 直接下载 (abs → pdf)                        │
│       ├─→ OpenAccess: 直接下载                               │
│       ├─→ 需付费: 标记为"仅摘要分析"                          │
│       └─→ 预印本: 检查多个镜像源                              │
│                                                              │
│  PDF Fetcher:                                                │
│  ├─→ 下载PDF到本地缓存 (data/pdfs/)                          │
│  ├─→ 校验文件完整性 (MD5/SHA256)                             │
│  ├─→ 检测是否为扫描版（需OCR）                               │
│  └─→ 记录元数据（大小、页数、来源）                          │
└─────────────────────────────────────────────────────────────┘
                              │
                              ▼
┌─────────────────────────────────────────────────────────────┐
│ Step 2: PDF解析与内容提取                                    │
├─────────────────────────────────────────────────────────────┤
│                                                              │
│  解析策略（按优先级）：                                       │
│                                                              │
│  方案A: Claude原生PDF支持 ⭐推荐                              │
│  ├─→ 直接将PDF传给Claude API                                 │
│  ├─→ Claude可以"看到"PDF内容（包括图表）                      │
│  ├─→ 优点：保留布局、图表理解、最准确                         │
│  └─→ 限制：文件大小限制，Token消耗较大                        │
│                                                              │
│  方案B: 文本提取 + 图像分析                                   │
│  ├─→ PyMuPDF/pdfplumber 提取文本                             │
│  ├─→ 分离提取图表图像                                        │
│  ├─→ 图表单独用Vision分析                                    │
│  └─→ 优点：灵活，可处理超长文档                               │
│                                                              │
│  方案C: 混合模式（默认）                                      │
│  ├─→ 短论文(<20页): 使用方案A                                │
│  ├─→ 长论文(>20页): 使用方案B + 智能分块                     │
│  └─→ 关键图表: 单独提取用Vision分析                          │
└─────────────────────────────────────────────────────────────┘
                              │
                              ▼
┌─────────────────────────────────────────────────────────────┐
│ Step 3: 结构化内容识别                                       │
├─────────────────────────────────────────────────────────────┤
│                                                              │
│  论文结构解析：                                               │
│  ├─→ Title (标题)                                           │
│  ├─→ Abstract (摘要)                                        │
│  ├─→ Introduction (引言) - 研究背景和动机                    │
│  ├─→ Related Work (相关工作) - 文献综述                      │
│  ├─→ Method (方法) - 核心贡献 ⭐重点分析                      │
│  ├─→ Experiments (实验)                                     │
│  │   ├─→ Setup (实验设置)                                   │
│  │   ├─→ Results (结果) ⭐重点分析                           │
│  │   └─→ Ablation (消融实验)                                │
│  ├─→ Discussion (讨论)                                      │
│  ├─→ Conclusion (结论)                                      │
│  ├─→ References (参考文献) - 提取引用关系                    │
│  └─→ Appendix (附录) - 补充材料                             │
│                                                              │
│  特殊内容提取：                                               │
│  ├─→ 表格 → 结构化数据                                      │
│  ├─→ 图表 → 图像 + 描述                                     │
│  ├─→ 算法伪代码 → 代码块                                    │
│  ├─→ 数学公式 → LaTeX                                       │
│  └─→ 代码片段 → 代码块                                      │
└─────────────────────────────────────────────────────────────┘
                              │
                              ▼
┌─────────────────────────────────────────────────────────────┐
│ Step 4: 深度分析（由多个Agent协作完成）                       │
├─────────────────────────────────────────────────────────────┤
│                                                              │
│  Reader Agent - 全文阅读理解                                  │
│  ├─→ 逐章节阅读，提取关键信息                                │
│  ├─→ 生成章节摘要                                           │
│  └─→ 标记重要段落和创新点                                    │
│                                                              │
│  Analyst Agent - 技术深度分析                                │
│  ├─→ 方法论分析：                                           │
│  │   ├─→ 核心算法解读                                       │
│  │   ├─→ 模型架构分析                                       │
│  │   ├─→ 关键创新点识别                                     │
│  │   └─→ 与SOTA方法对比                                     │
│  ├─→ 实验分析：                                             │
│  │   ├─→ 数据集和基线                                       │
│  │   ├─→ 结果解读                                           │
│  │   ├─→ 消融实验分析                                       │
│  │   └─→ 可视化图表解读                                     │
│  └─→ 复杂度分析：时间/空间/参数量                            │
│                                                              │
│  Critic Agent - 批判性评估                                   │
│  ├─→ 实验设计评估                                           │
│  │   ├─→ 基线选择是否合理？                                 │
│  │   ├─→ 数据集是否有代表性？                               │
│  │   ├─→ 评估指标是否全面？                                 │
│  │   └─→ 是否有统计显著性测试？                             │
│  ├─→ 结论验证                                               │
│  │   ├─→ 结论是否被数据支持？                               │
│  │   ├─→ 是否存在过度声称？                                 │
│  │   └─→ 泛化性如何？                                       │
│  └─→ 可复现性检查                                           │
│      ├─→ 超参数是否完整？                                   │
│      ├─→ 代码是否开源？                                     │
│      └─→ 数据是否可获取？                                   │
│                                                              │
│  Figure Analyst (新) - 图表专项分析                          │
│  ├─→ 架构图解读                                             │
│  ├─→ 实验结果图分析                                         │
│  ├─→ 对比图表分析                                           │
│  └─→ 可视化质量评估                                         │
└─────────────────────────────────────────────────────────────┘
```

### 9.4 长文档处理策略

```python
class ChunkStrategy:
    """长文档分块策略"""

    # 分块方式
    STRATEGIES = {
        "by_section": "按章节分块，保持语义完整",
        "by_tokens": "按Token数分块，适合超长章节",
        "by_page": "按页分块，保持布局信息",
        "hierarchical": "层级分块：先章节，再段落",
    }

    # 默认配置
    DEFAULT_CONFIG = {
        "max_chunk_tokens": 8000,      # 每块最大Token
        "overlap_tokens": 500,          # 块间重叠
        "preserve_sections": True,      # 尽量不跨章节
        "priority_sections": [          # 优先完整分析的章节
            "Abstract",
            "Method",
            "Experiments",
            "Conclusion"
        ],
    }

class PDFAnalysisConfig:
    """PDF分析配置"""

    # 分析深度级别
    DEPTH_LEVELS = {
        "quick": {
            "description": "快速浏览",
            "sections": ["Abstract", "Conclusion"],
            "figures": False,
            "time": "~30秒",
        },
        "standard": {
            "description": "标准分析",
            "sections": ["Abstract", "Method", "Experiments", "Conclusion"],
            "figures": True,  # 关键图表
            "time": "~2分钟",
        },
        "deep": {
            "description": "深度分析",
            "sections": "all",
            "figures": True,  # 所有图表
            "formulas": True,
            "references": True,
            "time": "~5分钟",
        },
        "comprehensive": {
            "description": "全面分析",
            "sections": "all",
            "figures": True,
            "formulas": True,
            "references": True,
            "code_analysis": True,
            "cross_reference": True,  # 与引用论文对比
            "time": "~10分钟",
        },
    }
```

### 9.5 PDF数据模型

```python
from dataclasses import dataclass
from typing import List, Optional, Dict
from enum import Enum

class FigureType(Enum):
    ARCHITECTURE = "architecture"    # 架构图
    RESULT_CHART = "result_chart"    # 结果图表
    COMPARISON = "comparison"        # 对比图
    VISUALIZATION = "visualization"  # 可视化
    ALGORITHM = "algorithm"          # 算法流程图
    OTHER = "other"

@dataclass
class Figure:
    """论文图表"""
    id: str
    figure_num: str              # "Figure 1", "Table 2"
    caption: str                 # 图表标题
    figure_type: FigureType
    page: int
    image_path: str              # 提取的图像路径
    analysis: Optional[str]      # AI分析结果

@dataclass
class Section:
    """论文章节"""
    title: str
    level: int                   # 1=一级标题, 2=二级标题
    content: str
    start_page: int
    end_page: int
    figures: List[Figure]
    key_points: List[str]        # 提取的关键点

@dataclass
class PDFContent:
    """PDF解析结果"""
    paper_id: str
    pdf_path: str
    total_pages: int

    # 结构化内容
    title: str
    authors: List[str]
    abstract: str
    sections: List[Section]
    figures: List[Figure]
    tables: List[Dict]
    equations: List[str]         # LaTeX格式
    references: List[Dict]

    # 元数据
    parse_method: str            # "claude_native" | "pymupdf" | "hybrid"
    parse_time: float
    token_count: int

@dataclass
class FullPaperAnalysis:
    """全文分析结果"""
    paper_id: str
    pdf_content: PDFContent

    # 分析结果
    executive_summary: str       # 一句话总结
    detailed_summary: str        # 详细摘要（500字）

    # 技术分析
    problem_statement: str       # 解决什么问题
    methodology: str             # 方法描述
    key_innovations: List[str]   # 核心创新点
    technical_details: str       # 技术细节

    # 实验分析
    datasets: List[str]
    baselines: List[str]
    main_results: str
    ablation_summary: str

    # 图表分析
    figure_analyses: List[Dict]

    # 批判性评估
    strengths: List[str]
    weaknesses: List[str]
    questions: List[str]         # 存疑之处
    reproducibility_score: float # 可复现性评分

    # 评分
    scores: Dict[str, float]     # innovation, rigor, clarity, impact
    overall_recommendation: str  # must_read | recommended | optional | skip

    # 元数据
    analysis_depth: str
    analysis_time: float
    total_tokens_used: int
```

### 9.6 Claude PDF分析集成

```python
import anthropic
from pathlib import Path
import base64

class ClaudePDFAnalyzer:
    """使用Claude原生能力分析PDF"""

    def __init__(self, api_key: str):
        self.client = anthropic.Anthropic(api_key=api_key)

    async def analyze_pdf_native(
        self,
        pdf_path: Path,
        analysis_prompt: str,
        model: str = "claude-sonnet-4-20250514"
    ) -> str:
        """
        使用Claude原生PDF支持进行分析
        Claude可以直接"看到"PDF内容，包括文本、图表、公式
        """
        # 读取PDF文件
        pdf_data = pdf_path.read_bytes()
        pdf_base64 = base64.standard_b64encode(pdf_data).decode("utf-8")

        message = self.client.messages.create(
            model=model,
            max_tokens=4096,
            messages=[
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "document",
                            "source": {
                                "type": "base64",
                                "media_type": "application/pdf",
                                "data": pdf_base64,
                            },
                        },
                        {
                            "type": "text",
                            "text": analysis_prompt
                        }
                    ],
                }
            ],
        )

        return message.content[0].text

    async def analyze_with_figures(
        self,
        pdf_path: Path,
        figures: List[Path],
        analysis_prompt: str
    ) -> str:
        """
        PDF文本 + 单独提取的图表一起分析
        适合需要重点分析图表的场景
        """
        content = []

        # 添加PDF
        pdf_data = pdf_path.read_bytes()
        content.append({
            "type": "document",
            "source": {
                "type": "base64",
                "media_type": "application/pdf",
                "data": base64.standard_b64encode(pdf_data).decode("utf-8"),
            },
        })

        # 添加重点图表
        for fig_path in figures:
            img_data = fig_path.read_bytes()
            media_type = "image/png" if fig_path.suffix == ".png" else "image/jpeg"
            content.append({
                "type": "image",
                "source": {
                    "type": "base64",
                    "media_type": media_type,
                    "data": base64.standard_b64encode(img_data).decode("utf-8"),
                },
            })

        content.append({"type": "text", "text": analysis_prompt})

        message = self.client.messages.create(
            model="claude-sonnet-4-20250514",
            max_tokens=4096,
            messages=[{"role": "user", "content": content}],
        )

        return message.content[0].text

# 分析Prompt模板
PDF_ANALYSIS_PROMPTS = {
    "full_analysis": """
请对这篇学术论文进行全面深入的分析。

## 请提供以下内容：

### 1. 概述
- 一句话总结这篇论文
- 研究领域和子方向

### 2. 问题与动机
- 论文要解决什么问题？
- 为什么这个问题重要？
- 现有方法的不足是什么？

### 3. 方法（核心贡献）
- 提出的方法/模型/算法是什么？
- 核心创新点有哪些？（列举3-5点）
- 关键技术细节

### 4. 实验
- 使用了哪些数据集？
- 对比了哪些基线方法？
- 主要实验结果如何？
- 消融实验说明了什么？

### 5. 图表分析
- 分析论文中的关键图表
- 架构图说明了什么？
- 结果图表的关键发现

### 6. 批判性评估
- 优点（3-5点）
- 不足/局限性（3-5点）
- 存疑之处

### 7. 评分（1-10分）
- 创新性：
- 严谨性：
- 清晰度：
- 影响力：

### 8. 推荐阅读
- 推荐级别：必读/推荐/可选/跳过
- 适合读者：
- 相关论文推荐：
""",

    "quick_summary": """
请快速总结这篇论文的核心内容（200字以内）：
1. 解决什么问题
2. 用什么方法
3. 取得什么效果
4. 主要创新点
""",

    "technical_deep_dive": """
请对这篇论文的技术方法进行深入分析：

1. 详细解释核心算法/模型架构
2. 关键数学公式的含义
3. 与现有方法的技术对比
4. 实现的关键细节
5. 计算复杂度分析
6. 潜在的改进方向
""",

    "critical_review": """
请以审稿人的视角对这篇论文进行批判性评审：

1. 研究动机是否充分？
2. 方法是否有理论依据？
3. 实验设计是否严谨？
   - 基线选择是否公平？
   - 数据集是否有代表性？
   - 是否有统计显著性测试？
4. 结论是否被数据支持？
5. 是否存在过度声称？
6. 可复现性如何？
7. 主要的weakness是什么？
8. 需要作者clarify的问题
""",
}
```

### 9.7 PDF存储与缓存

```python
class PDFStorage:
    """PDF存储管理"""

    def __init__(self, base_path: Path):
        self.base_path = base_path
        self.pdf_dir = base_path / "pdfs"
        self.cache_dir = base_path / "cache"
        self.figures_dir = base_path / "figures"

        # 创建目录
        for dir_path in [self.pdf_dir, self.cache_dir, self.figures_dir]:
            dir_path.mkdir(parents=True, exist_ok=True)

    def get_pdf_path(self, paper_id: str) -> Path:
        """获取PDF存储路径"""
        # 按日期组织: pdfs/2024/01/paper_id.pdf
        return self.pdf_dir / paper_id[:4] / paper_id[4:6] / f"{paper_id}.pdf"

    def get_cache_path(self, paper_id: str, cache_type: str) -> Path:
        """获取缓存路径（解析结果、分析结果等）"""
        return self.cache_dir / f"{paper_id}_{cache_type}.json"

    def get_figures_dir(self, paper_id: str) -> Path:
        """获取图表存储目录"""
        fig_dir = self.figures_dir / paper_id
        fig_dir.mkdir(parents=True, exist_ok=True)
        return fig_dir

# 缓存策略
class AnalysisCache:
    """分析结果缓存，避免重复调用API"""

    def __init__(self, storage: PDFStorage):
        self.storage = storage

    def get_cached_analysis(
        self,
        paper_id: str,
        analysis_type: str,
        max_age_days: int = 30
    ) -> Optional[Dict]:
        """获取缓存的分析结果"""
        cache_path = self.storage.get_cache_path(paper_id, analysis_type)
        if not cache_path.exists():
            return None

        # 检查缓存是否过期
        cache_time = datetime.fromtimestamp(cache_path.stat().st_mtime)
        if (datetime.now() - cache_time).days > max_age_days:
            return None

        return json.loads(cache_path.read_text())

    def save_analysis(
        self,
        paper_id: str,
        analysis_type: str,
        result: Dict
    ):
        """保存分析结果到缓存"""
        cache_path = self.storage.get_cache_path(paper_id, analysis_type)
        cache_path.write_text(json.dumps(result, ensure_ascii=False, indent=2))
```

### 9.8 更新后的Agent角色

新增/修改的Agent：

| Agent | 职责变化 |
|-------|----------|
| **PDF Specialist** (新增) | PDF获取、解析、分块管理 |
| **Figure Analyst** (新增) | 专门分析论文图表 |
| Reader | 扩展支持全文阅读 |
| Analyst | 扩展支持深度技术分析 |
| Critic | 扩展支持全文批判性评估 |

### 9.9 PDF分析工作流

```
用户请求深度分析某篇论文
            │
            ▼
┌───────────────────────────────┐
│ Coordinator分配任务           │
└───────────────┬───────────────┘
                │
                ▼
┌───────────────────────────────┐
│ PDF Specialist                │
│ ├─→ 检查本地缓存              │
│ ├─→ 下载PDF（如需要）         │
│ ├─→ 选择解析策略              │
│ ├─→ 提取结构化内容            │
│ └─→ 提取关键图表              │
└───────────────┬───────────────┘
                │
        ┌───────┴───────┐
        ▼               ▼
┌──────────────┐ ┌──────────────┐
│ Reader       │ │Figure Analyst│
│ 全文阅读理解  │ │ 图表专项分析  │
└──────┬───────┘ └──────┬───────┘
       │                │
       └───────┬────────┘
               ▼
┌───────────────────────────────┐
│ Analyst - 技术深度分析         │
│ ├─→ 方法论分析                │
│ ├─→ 实验分析                  │
│ └─→ 复杂度分析                │
└───────────────┬───────────────┘
                │
                ▼
┌───────────────────────────────┐
│ Critic - 批判性全文评估        │
│ ├─→ 验证实验设计              │
│ ├─→ 检查结论合理性            │
│ └─→ 评估可复现性              │
└───────────────┬───────────────┘
                │
                ▼
┌───────────────────────────────┐
│ Synthesizer - 综合分析报告     │
└───────────────┬───────────────┘
                │
                ▼
┌───────────────────────────────┐
│ Writer - 生成深度分析报告      │
│ ├─→ 完整技术报告              │
│ ├─→ 精简摘要版                │
│ └─→ 图文并茂版                │
└───────────────────────────────┘
```

---

## 八、设计原则总结

1. **专业分工**：每个Agent专注一件事，做到极致
2. **协作增强**：通过讨论和评审提升分析质量
3. **质量优先**：多层审核，宁缺毋滥
4. **透明可解释**：所有分析都附带理由和置信度
5. **持续进化**：从反馈中学习，不断优化
6. **用户中心**：最终服务于用户快速了解前沿的目标
