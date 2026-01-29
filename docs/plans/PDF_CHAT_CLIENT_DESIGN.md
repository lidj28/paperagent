# PDF Chat Client 设计方案

> 类 Cherry Studio 的 PDF 智能阅读与对话客户端

---

## 一、产品愿景

打造一个**专业级 PDF 智能阅读客户端**，提供：
- 沉浸式 PDF 阅读体验
- 选区级精准问答
- 多模型自由切换
- VSCode 风格的灵活布局
- 知识库深度集成

---

## 二、核心功能设计

### 2.1 布局系统（VSCode 风格）

```
┌─────────────────────────────────────────────────────────────────────────┐
│  [≡]  PaperAgent - PDF Chat                              [─] [□] [×]   │
├─────────────────────────────────────────────────────────────────────────┤
│ ┌──┐ ┌──────────────────────────┬─────────────────────────────────────┐│
│ │📁│ │                          │                                     ││
│ │💬│ │                          │  Chat Panel                         ││
│ │🔧│ │     PDF Viewer           │  ┌─────────────────────────────────┐││
│ │📚│ │                          │  │ Model: [Claude 3.5 ▼] [⚙]      │││
│ │──│ │     (可拖拽调整宽度)      │  ├─────────────────────────────────┤││
│ │🔍│ │                          │  │                                 │││
│ │🎤│ │                          │  │  Messages Area                  │││
│ │──│ │                          │  │  (流式Markdown渲染)              │││
│ │⬆️│ │                          │  │                                 │││
│ └──┘ │                          │  │                                 │││
│      │                          │  ├─────────────────────────────────┤││
│      │                          │  │ [📎] [🔗] [🎤] [输入框    ] [➤]│││
│      │                          │  └─────────────────────────────────┘││
│      └──────────────────────────┴─────────────────────────────────────┘│
└─────────────────────────────────────────────────────────────────────────┘
```

**左侧活动栏（Activity Bar）**：
| 图标 | 功能 | 说明 |
|-----|------|-----|
| 📁 | 会话管理 | 多PDF会话列表、搜索、分组 |
| 💬 | 聊天面板 | 当前对话、快捷操作 |
| 🔧 | MCP/Skills | 工具集成、技能管理 |
| 📚 | 知识库 | 跨文档知识检索 |
| 🔍 | 联网搜索 | Web搜索增强 |
| 🎤 | 语音输入 | 语音转文字 |
| ⬆️ | 上传 | 快速上传PDF/图片 |

**布局特性**：
- 分割线可拖拽调整 PDF/Chat 比例
- 面板可最小化/最大化
- 支持横向/纵向分割切换
- 记忆用户布局偏好

---

### 2.2 会话管理系统

```
SessionManager
├── 会话列表
│   ├── 按时间分组（今天/本周/更早）
│   ├── 搜索过滤
│   ├── 批量操作（删除/导出）
│   └── 拖拽排序
├── 会话详情
│   ├── 重命名
│   ├── 收藏/置顶
│   ├── 标签管理
│   └── 消息统计
└── 会话操作
    ├── 新建会话
    ├── 复制会话
    ├── 导出会话（MD/JSON/PDF）
    └── 分享会话（生成链接/图片）
```

**数据模型扩展**：

```typescript
interface ChatSession {
  id: string
  title: string
  // 新增字段
  type: 'pdf' | 'knowledge' | 'general'  // 会话类型
  files: AttachedFile[]                   // 附件列表
  tags: string[]                          // 标签
  pinned: boolean                         // 置顶
  archived: boolean                       // 归档
  settings: SessionSettings               // 会话级设置
  created_at: datetime
  updated_at: datetime
}

interface AttachedFile {
  id: string
  type: 'pdf' | 'image' | 'text'
  filename: string
  path: string
  size: number
  thumbnail?: string  // base64 缩略图
}

interface SessionSettings {
  model_id: string              // 使用的模型
  temperature: number           // 温度
  system_prompt?: string        // 自定义系统提示
  context_length: number        // 上下文长度
  enable_web_search: boolean    // 启用联网搜索
  enable_knowledge_base: boolean // 启用知识库
}
```

---

### 2.3 多模型切换

```
┌─────────────────────────────────────┐
│  Select Model                    ✕  │
├─────────────────────────────────────┤
│  🔍 Search models...                │
├─────────────────────────────────────┤
│  ★ Recently Used                    │
│  ├─ ● Claude 3.5 Sonnet    [✓]     │
│  └─ ○ GPT-4 Turbo                   │
├─────────────────────────────────────┤
│  Anthropic                          │
│  ├─ Claude 3.5 Sonnet (200K)       │
│  ├─ Claude 3 Opus (200K)           │
│  └─ Claude 3 Haiku (200K)          │
├─────────────────────────────────────┤
│  OpenAI                             │
│  ├─ GPT-4 Turbo (128K)             │
│  ├─ GPT-4o (128K)                  │
│  └─ GPT-3.5 Turbo (16K)            │
├─────────────────────────────────────┤
│  Google                             │
│  ├─ Gemini 2.0 Flash               │
│  └─ Gemini 1.5 Pro (2M)            │
├─────────────────────────────────────┤
│  [⚙ Manage Providers]              │
└─────────────────────────────────────┘
```

**特性**：
- 实时切换，无需重启会话
- 显示模型能力标签（Vision/PDF/Tools）
- 显示上下文窗口大小
- 记录最近使用
- 支持模型能力自动检测（是否支持图片/PDF）

---

### 2.4 PDF 选区交互

```
用户操作                              系统响应
─────────────────────────────────────────────────────
1. 鼠标选中文本                    → 浮动工具栏出现
   ┌─────────────────────┐
   │ [解释] [翻译] [总结] [提问]   │
   └─────────────────────┘

2. 点击"提问"                      → 选区内容填入输入框
   输入框显示: "关于 '[选中文本]':"

3. 框选区域(Shift+拖拽)            → 截图该区域
                                    → 作为图片附件发送

4. 右键菜单                        → 高级操作
   ┌─────────────────────┐
   │ 添加到知识库          │
   │ 复制引用格式          │
   │ 在新对话中讨论        │
   │ 生成笔记             │
   └─────────────────────┘
```

**选区数据结构**：

```typescript
interface Selection {
  type: 'text' | 'bbox' | 'page'
  text?: string
  page_index: number
  bbox?: { x0: number, y0: number, x1: number, y1: number }
  screenshot?: string  // base64 图片（框选时）
}
```

---

### 2.5 附件系统（多文件支持）

```
┌─────────────────────────────────────────────────┐
│  Attachments                              [+]   │
├─────────────────────────────────────────────────┤
│  ┌─────┐  ┌─────┐  ┌─────┐  ┌─────┐           │
│  │ PDF │  │ IMG │  │ IMG │  │ TXT │  [+ Add]  │
│  │ 📄  │  │ 🖼️  │  │ 🖼️  │  │ 📝  │           │
│  │paper│  │fig1 │  │fig2 │  │note │           │
│  └──✕──┘  └──✕──┘  └──✕──┘  └──✕──┘           │
└─────────────────────────────────────────────────┘
```

**支持的文件类型**：
- PDF: 自动提取文本、构建索引
- 图片: PNG/JPG/WebP，支持 Vision 模型分析
- 文本: TXT/MD/JSON，作为上下文
- 代码: 常见编程语言文件

**API 扩展**：

```python
# POST /api/pdf-chat/sessions/{id}/attachments
async def add_attachment(
    session_id: str,
    file: UploadFile,
    attachment_type: str = "auto"  # auto/pdf/image/text
):
    ...

# DELETE /api/pdf-chat/sessions/{id}/attachments/{attachment_id}
async def remove_attachment(session_id: str, attachment_id: str):
    ...
```

---

### 2.6 Prompt 模板系统

```
┌─────────────────────────────────────────────────┐
│  Prompt Templates                         [+]   │
├─────────────────────────────────────────────────┤
│  📌 Pinned                                      │
│  ├─ 📝 总结全文                                 │
│  ├─ 🔍 提取关键信息                              │
│  └─ 📊 分析数据表格                              │
├─────────────────────────────────────────────────┤
│  📁 论文分析                                    │
│  ├─ 方法论分析                                  │
│  ├─ 实验设计评估                                │
│  ├─ 创新点总结                                  │
│  └─ 局限性分析                                  │
├─────────────────────────────────────────────────┤
│  📁 翻译与解释                                  │
│  ├─ 中英互译                                    │
│  ├─ 术语解释                                    │
│  └─ 简化表述                                    │
└─────────────────────────────────────────────────┘
```

**模板数据结构**：

```typescript
interface PromptTemplate {
  id: string
  name: string
  description: string
  category: string
  icon: string
  prompt: string           // 模板内容，支持变量 {{selection}}, {{context}}
  variables: Variable[]    // 用户输入变量
  pinned: boolean
  usage_count: number
  created_at: datetime
}

interface Variable {
  name: string
  label: string
  type: 'text' | 'select' | 'number'
  default?: any
  options?: string[]  // select 类型的选项
}
```

**内置模板**：

```yaml
- name: 总结全文
  prompt: |
    请对以下文档进行全面总结，包括：
    1. 主要观点和结论
    2. 核心论据
    3. 关键数据

    文档内容：
    {{context}}

- name: 解释选中内容
  prompt: |
    请用通俗易懂的语言解释以下内容：

    "{{selection}}"

    要求：
    - 先给出简洁定义
    - 再详细解释
    - 如有必要，举例说明

- name: 翻译为中文
  prompt: |
    请将以下内容翻译为{{target_language}}，保持学术准确性：

    "{{selection}}"
  variables:
    - name: target_language
      label: 目标语言
      type: select
      options: [中文, English, 日本語]
      default: 中文
```

---

### 2.7 联网搜索增强

```
用户: 这篇论文的方法和最新的SOTA相比如何？

系统流程:
1. 识别需要联网搜索
2. 生成搜索查询: "transformer attention mechanism SOTA 2024"
3. 执行搜索 (Tavily / SerpAPI / Bing)
4. 提取相关信息
5. 结合PDF内容生成回答

响应:
┌─────────────────────────────────────────────────┐
│ 🔍 已搜索相关资料                                │
│ ├─ arxiv.org: "FlashAttention-2: Faster..."    │
│ ├─ paperswithcode.com: "Attention Is All..."   │
│ └─ github.com: "attention-mechanisms"          │
├─────────────────────────────────────────────────┤
│                                                 │
│ 根据我搜索到的最新信息，这篇论文的方法...         │
│                                                 │
│ **与SOTA对比**:                                 │
│ 1. FlashAttention-2 (2023): ...                │
│ 2. ...                                          │
│                                                 │
│ 📚 引用来源: [1] arxiv:2307.xxx [2] ...         │
└─────────────────────────────────────────────────┘
```

**配置**：

```typescript
interface WebSearchConfig {
  enabled: boolean
  provider: 'tavily' | 'serpapi' | 'bing' | 'google'
  api_key: string
  max_results: number
  include_domains?: string[]  // 白名单
  exclude_domains?: string[]  // 黑名单
  auto_trigger: boolean       // 自动判断是否需要搜索
}
```

---

### 2.8 知识库集成

```
┌─────────────────────────────────────────────────┐
│  Knowledge Base                          [⚙]   │
├─────────────────────────────────────────────────┤
│  🔍 Search knowledge...                         │
├─────────────────────────────────────────────────┤
│  📚 My Collections                              │
│  ├─ 📁 Transformer Papers (12 docs)            │
│  ├─ 📁 MLOps Notes (8 docs)                    │
│  └─ 📁 Research Ideas (5 docs)                 │
├─────────────────────────────────────────────────┤
│  🔗 Active in This Chat                        │
│  ├─ ✓ Transformer Papers                       │
│  └─ ○ MLOps Notes                              │
├─────────────────────────────────────────────────┤
│  📊 Recent Queries                              │
│  ├─ "attention mechanism" → 5 results          │
│  └─ "batch normalization" → 3 results          │
└─────────────────────────────────────────────────┘
```

**知识库 API**：

```python
# 创建知识库
POST /api/knowledge/collections
{
    "name": "Transformer Papers",
    "description": "关于Transformer架构的论文集合"
}

# 添加文档到知识库
POST /api/knowledge/collections/{id}/documents
{
    "document_id": "paper_123",  # 或上传新文件
    "metadata": {...}
}

# 知识检索
POST /api/knowledge/search
{
    "query": "attention mechanism",
    "collection_ids": ["col_1", "col_2"],
    "top_k": 5
}
```

---

### 2.9 MCP/Skills 面板

```
┌─────────────────────────────────────────────────┐
│  Tools & Skills                          [+]   │
├─────────────────────────────────────────────────┤
│  🔌 MCP Servers                                │
│  ├─ ● filesystem (connected)                   │
│  │   └─ read_file, write_file, list_dir        │
│  ├─ ● arxiv (connected)                        │
│  │   └─ search, get_paper, download            │
│  └─ ○ browser (disconnected)                   │
├─────────────────────────────────────────────────┤
│  ⚡ Skills                                      │
│  ├─ 📊 statistical-analysis                    │
│  ├─ 📝 scientific-writing                      │
│  ├─ 🔬 peer-review                             │
│  └─ 📚 literature-review                       │
├─────────────────────────────────────────────────┤
│  🛠️ Quick Actions                              │
│  ├─ [分析论文] [生成摘要] [对比研究]            │
│  └─ [提取数据] [生成图表] [翻译全文]            │
└─────────────────────────────────────────────────┘
```

---

### 2.10 语音输入

```
┌─────────────────────────────────────────────────┐
│  🎤 Voice Input                          [⚙]   │
├─────────────────────────────────────────────────┤
│                                                 │
│            ◉ ◉ ◉ ◉ ◉ ◉ ◉ ◉                    │
│                                                 │
│           🎤 Listening...                       │
│                                                 │
│  "这篇论文的主要创新点是什么？"                   │
│                                                 │
│  [Cancel]                          [Send ➤]    │
└─────────────────────────────────────────────────┘
```

**实现方案**：
- Web Speech API (浏览器原生)
- Whisper API (OpenAI，更准确)
- 本地 Whisper 模型（离线可用）

---

### 2.11 对话导出与分享

**导出格式**：

```
┌─────────────────────────────────────────────────┐
│  Export Conversation                      ✕    │
├─────────────────────────────────────────────────┤
│  Format:                                        │
│  ○ Markdown (.md)                              │
│  ● PDF Document (.pdf)                         │
│  ○ JSON (raw data)                             │
│  ○ HTML (styled)                               │
├─────────────────────────────────────────────────┤
│  Options:                                       │
│  ☑ Include timestamps                          │
│  ☑ Include citations                           │
│  ☐ Include system messages                     │
│  ☑ Include PDF excerpts                        │
├─────────────────────────────────────────────────┤
│  [Cancel]                        [Export ⬇]    │
└─────────────────────────────────────────────────┘
```

**分享功能**：

```
┌─────────────────────────────────────────────────┐
│  Share Conversation                       ✕    │
├─────────────────────────────────────────────────┤
│  📸 Share as Image                             │
│  ├─ Preview: [对话截图预览]                     │
│  └─ [Copy Image] [Save Image]                  │
├─────────────────────────────────────────────────┤
│  🔗 Share Link (Coming Soon)                   │
│  ├─ Expiration: [7 days ▼]                     │
│  └─ [Generate Link]                            │
└─────────────────────────────────────────────────┘
```

---

## 三、技术架构

### 3.1 前端架构

```
frontend/src/
├── views/
│   └── PdfChatView.vue              # 主视图（重构）
├── components/
│   └── pdf-chat/                    # PDF Chat 组件
│       ├── layout/
│       │   ├── ActivityBar.vue      # 左侧活动栏
│       │   ├── SplitPane.vue        # 可拖拽分割面板
│       │   └── PanelContainer.vue   # 面板容器
│       ├── viewer/
│       │   ├── PdfViewer.vue        # PDF 渲染器
│       │   ├── SelectionToolbar.vue # 选区工具栏
│       │   ├── PageNavigator.vue    # 页面导航
│       │   └── ZoomControl.vue      # 缩放控制
│       ├── chat/
│       │   ├── ChatPanel.vue        # 聊天面板
│       │   ├── MessageList.vue      # 消息列表
│       │   ├── MessageItem.vue      # 单条消息
│       │   ├── InputArea.vue        # 输入区域
│       │   └── AttachmentBar.vue    # 附件栏
│       ├── session/
│       │   ├── SessionList.vue      # 会话列表
│       │   ├── SessionItem.vue      # 会话项
│       │   └── SessionSettings.vue  # 会话设置
│       ├── model/
│       │   ├── ModelSelector.vue    # 模型选择器
│       │   └── ModelCard.vue        # 模型卡片
│       ├── tools/
│       │   ├── ToolsPanel.vue       # 工具面板
│       │   ├── McpServerList.vue    # MCP 服务器列表
│       │   └── SkillList.vue        # 技能列表
│       ├── knowledge/
│       │   ├── KnowledgePanel.vue   # 知识库面板
│       │   └── CollectionList.vue   # 集合列表
│       ├── prompt/
│       │   ├── PromptLibrary.vue    # Prompt 模板库
│       │   └── PromptEditor.vue     # 模板编辑器
│       └── export/
│           ├── ExportModal.vue      # 导出弹窗
│           └── ShareModal.vue       # 分享弹窗
├── composables/
│   ├── usePdfChat.ts                # PDF Chat 核心逻辑
│   ├── useSelection.ts              # 选区管理
│   ├── useVoiceInput.ts             # 语音输入
│   ├── useWebSearch.ts              # 联网搜索
│   └── useKnowledge.ts              # 知识库
├── stores/
│   ├── pdfChat.ts                   # PDF Chat 状态
│   ├── sessions.ts                  # 会话管理
│   ├── prompts.ts                   # Prompt 模板
│   └── layout.ts                    # 布局偏好
└── api/
    ├── pdfChat.ts                   # PDF Chat API
    ├── knowledge.ts                 # 知识库 API
    ├── webSearch.ts                 # 搜索 API
    └── export.ts                    # 导出 API
```

### 3.2 后端 API 扩展

```python
# src/web/routes/pdf_chat_v2.py

# 会话管理
POST   /api/v2/pdf-chat/sessions                    # 创建会话
GET    /api/v2/pdf-chat/sessions                    # 会话列表
GET    /api/v2/pdf-chat/sessions/{id}               # 会话详情
PUT    /api/v2/pdf-chat/sessions/{id}               # 更新会话
DELETE /api/v2/pdf-chat/sessions/{id}               # 删除会话
POST   /api/v2/pdf-chat/sessions/{id}/duplicate     # 复制会话

# 附件管理
POST   /api/v2/pdf-chat/sessions/{id}/attachments   # 添加附件
DELETE /api/v2/pdf-chat/sessions/{id}/attachments/{aid}  # 删除附件

# 消息与对话
POST   /api/v2/pdf-chat/sessions/{id}/messages      # 发送消息 (SSE)
DELETE /api/v2/pdf-chat/sessions/{id}/messages      # 清空消息
PUT    /api/v2/pdf-chat/sessions/{id}/context       # 更新上下文设置

# 导出
GET    /api/v2/pdf-chat/sessions/{id}/export        # 导出对话
POST   /api/v2/pdf-chat/sessions/{id}/share         # 生成分享

# 联网搜索
POST   /api/v2/search/web                           # 联网搜索
GET    /api/v2/search/config                        # 搜索配置

# Prompt 模板
GET    /api/v2/prompts                              # 模板列表
POST   /api/v2/prompts                              # 创建模板
PUT    /api/v2/prompts/{id}                         # 更新模板
DELETE /api/v2/prompts/{id}                         # 删除模板
```

### 3.3 数据库 Schema 扩展

```sql
-- 会话表扩展
ALTER TABLE pdf_chat_sessions ADD COLUMN session_type TEXT DEFAULT 'pdf';
ALTER TABLE pdf_chat_sessions ADD COLUMN tags TEXT DEFAULT '[]';  -- JSON
ALTER TABLE pdf_chat_sessions ADD COLUMN pinned INTEGER DEFAULT 0;
ALTER TABLE pdf_chat_sessions ADD COLUMN archived INTEGER DEFAULT 0;
ALTER TABLE pdf_chat_sessions ADD COLUMN settings TEXT DEFAULT '{}';  -- JSON

-- 附件表
CREATE TABLE pdf_chat_attachments (
    id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL,
    type TEXT NOT NULL,  -- pdf/image/text
    filename TEXT NOT NULL,
    path TEXT NOT NULL,
    size INTEGER,
    thumbnail TEXT,  -- base64
    metadata TEXT DEFAULT '{}',  -- JSON
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (session_id) REFERENCES pdf_chat_sessions(id) ON DELETE CASCADE
);

-- Prompt 模板表
CREATE TABLE prompt_templates (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    description TEXT,
    category TEXT,
    icon TEXT DEFAULT '📝',
    prompt TEXT NOT NULL,
    variables TEXT DEFAULT '[]',  -- JSON
    pinned INTEGER DEFAULT 0,
    usage_count INTEGER DEFAULT 0,
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
    updated_at DATETIME
);

-- 联网搜索配置
CREATE TABLE search_config (
    id INTEGER PRIMARY KEY,
    provider TEXT NOT NULL,
    api_key TEXT,  -- 加密存储
    settings TEXT DEFAULT '{}',
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP
);
```

---

## 四、实现路线图

### Phase 1: 布局系统重构 (1周)

**目标**: VSCode 风格的灵活布局

- [ ] 实现 SplitPane 可拖拽分割组件
- [ ] 实现 ActivityBar 活动栏
- [ ] 实现面板切换动画
- [ ] 布局状态持久化
- [ ] 响应式适配

### Phase 2: 会话管理增强 (1周)

**目标**: 完善的会话管理体验

- [ ] 会话分组（时间/标签）
- [ ] 会话搜索
- [ ] 会话重命名/置顶/归档
- [ ] 批量操作
- [ ] 会话复制

### Phase 3: 多模型切换 (3天)

**目标**: 流畅的模型切换体验

- [ ] 模型选择器 UI
- [ ] 模型能力标签显示
- [ ] 最近使用记录
- [ ] 会话级模型设置

### Phase 4: 附件系统 (1周)

**目标**: 支持多文件上下文

- [ ] 图片上传与预览
- [ ] 多 PDF 支持
- [ ] 文本文件支持
- [ ] 附件管理 UI

### Phase 5: 选区交互优化 (3天)

**目标**: 精准的选区问答体验

- [ ] 优化文本选择
- [ ] 框选截图功能
- [ ] 浮动工具栏
- [ ] 右键菜单

### Phase 6: Prompt 模板 (3天)

**目标**: 高效的提问模板

- [ ] 模板 CRUD
- [ ] 模板分类
- [ ] 变量系统
- [ ] 内置模板

### Phase 7: 联网搜索 (4天)

**目标**: Web 搜索增强回答

- [ ] 搜索 API 集成
- [ ] 自动搜索触发
- [ ] 搜索结果展示
- [ ] 引用来源标注

### Phase 8: 知识库集成 (4天)

**目标**: 跨文档知识检索

- [ ] 知识库面板
- [ ] 集合管理
- [ ] 会话级知识库启用
- [ ] 检索结果展示

### Phase 9: 导出分享 (2天)

**目标**: 对话导出与分享

- [ ] 多格式导出
- [ ] 对话截图
- [ ] 分享链接（可选）

### Phase 10: 语音输入 (2天)

**目标**: 语音转文字输入

- [ ] Web Speech API 集成
- [ ] 语音 UI
- [ ] Whisper API 集成（可选）

---

## 五、关键技术选型

| 功能 | 技术方案 | 备选方案 |
|-----|---------|---------|
| PDF 渲染 | PDF.js 4.x | Mozilla pdfjs-dist |
| 可拖拽布局 | Vue Splitpanes | 自实现 |
| Markdown 渲染 | marked + highlight.js | markdown-it |
| 流式响应 | SSE (EventSource) | WebSocket |
| 语音输入 | Web Speech API | Whisper API |
| 联网搜索 | Tavily API | SerpAPI, Bing |
| 向量检索 | FAISS | Chroma, Milvus |
| 状态管理 | Pinia | Vuex |

---

## 六、UI/UX 设计要点

### 6.1 主题色彩

```css
:root {
  /* 主色调 - 科技蓝 */
  --c-primary: #00f2ff;
  --c-primary-dim: rgba(0, 242, 255, 0.15);

  /* 辅助色 - 绿色 (成功) */
  --c-secondary: #00ff9d;

  /* 警告/错误 */
  --c-alert: #ff3e3e;
  --c-warning: #ffb800;

  /* 背景 */
  --bg-main: #0a0e14;
  --bg-panel: #111822;

  /* 文字 */
  --c-text-main: #e6e6e6;
  --c-text-muted: #6b7280;
}
```

### 6.2 交互动效

- 面板切换: 200ms ease-out
- 消息出现: 淡入 + 上移
- 按钮悬停: 轻微放大 + 发光
- 拖拽: 实时预览 + 吸附

### 6.3 快捷键

| 快捷键 | 功能 |
|-------|------|
| `Ctrl+N` | 新建会话 |
| `Ctrl+O` | 上传文件 |
| `Ctrl+/` | 打开 Prompt 模板 |
| `Ctrl+Enter` | 发送消息 |
| `Escape` | 取消当前操作 |
| `Ctrl+B` | 切换侧边栏 |
| `Ctrl+Shift+E` | 导出对话 |

---

## 七、性能考量

1. **PDF 渲染优化**
   - 虚拟滚动，只渲染可见页面
   - 缩略图懒加载
   - Web Worker 处理 PDF 解析

2. **消息列表优化**
   - 虚拟滚动
   - Markdown 渲染缓存
   - 代码高亮懒执行

3. **文件上传优化**
   - 分片上传大文件
   - 压缩图片
   - 上传进度显示

4. **搜索性能**
   - 防抖处理
   - 结果缓存
   - 增量搜索

---

## 八、安全考量

1. **API Key 安全**
   - 后端存储加密
   - 前端不暴露完整 key
   - 环境变量注入

2. **文件上传安全**
   - 类型白名单
   - 大小限制
   - 病毒扫描（可选）

3. **内容安全**
   - XSS 防护
   - CSP 策略
   - 敏感信息过滤

---

*文档版本: 1.0*
*创建日期: 2026-01-29*
*作者: PaperAgent Team*
