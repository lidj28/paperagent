# PaperAgent 前端设计方案

## 一、现状分析

### 已有资源
- **设计稿**: `frontend_design/` 中有完整的 HTML/CSS 静态原型（6个页面 + 1个CSS）
- **后端 API**: FastAPI 已实现 30+ 个 REST 端点（`src/web/`）
- **数据契约**: Pydantic v2.1 模型完备（`src/models/`）

### 需要创建
- Vue 3 + TypeScript + Vite 前端项目
- Tauri 2.0 桌面壳（Cargo.toml, tauri.conf.json, Rust入口）
- 全部 Vue 组件、路由、状态管理

---

## 二、技术栈选型

| 层级 | 技术 | 理由 |
|------|------|------|
| 框架 | Vue 3 (Composition API) | 架构文档已约定 |
| 语言 | TypeScript | 类型安全，与后端 Pydantic 对齐 |
| 构建 | Vite 6 | Tauri 官方推荐，HMR 快 |
| 路由 | Vue Router 4 | 标准方案 |
| 状态 | Pinia | Vue 3 官方状态管理 |
| HTTP | Axios | 拦截器 + 取消支持 |
| 样式 | CSS Variables + Scoped CSS | 沿用 `styles.css` 的主题变量体系 |
| 图标 | Material Symbols Outlined | 与设计稿一致 |
| PDF | PDF.js | 架构文档已约定 |
| 桌面 | Tauri 2.0 | 架构文档已约定，Windows 客户端 |

---

## 三、目录结构

```
paperagent/
├── frontend/                    # Vue 3 前端项目根目录
│   ├── index.html
│   ├── package.json
│   ├── vite.config.ts
│   ├── tsconfig.json
│   ├── env.d.ts
│   │
│   ├── public/
│   │   └── favicon.ico
│   │
│   └── src/
│       ├── main.ts              # 入口
│       ├── App.vue              # 根组件
│       │
│       ├── assets/
│       │   └── styles/
│       │       ├── variables.css    # CSS 变量（从 styles.css 提取）
│       │       ├── base.css         # 全局基础样式
│       │       ├── components.css   # 公共组件样式（hud-card, btn-cyber等）
│       │       └── scrollbar.css    # 滚动条样式
│       │
│       ├── router/
│       │   └── index.ts         # 路由配置
│       │
│       ├── stores/              # Pinia stores
│       │   ├── papers.ts        # 论文列表/详情
│       │   ├── analysis.ts      # 分析结果
│       │   ├── chat.ts          # PDF对话会话
│       │   ├── agents.ts        # Agent 状态
│       │   ├── settings.ts      # 应用设置
│       │   └── theme.ts         # 主题切换
│       │
│       ├── api/                 # API 层
│       │   ├── client.ts        # Axios 实例配置
│       │   ├── papers.ts        # /api/papers 相关
│       │   ├── analysis.ts      # /api/analyze 相关
│       │   ├── chat.ts          # /api/chat 相关
│       │   ├── agents.ts        # /api/agents 相关
│       │   ├── reports.ts       # /api/report 相关
│       │   ├── crawler.ts       # /api/crawl 相关
│       │   └── settings.ts      # /api/settings 相关
│       │
│       ├── types/               # TypeScript 类型（对齐 Pydantic 模型）
│       │   ├── paper.ts
│       │   ├── analysis.ts
│       │   ├── evidence.ts
│       │   ├── chat.ts
│       │   └── agent.ts
│       │
│       ├── composables/         # 组合式函数
│       │   ├── useTheme.ts      # 主题切换
│       │   ├── usePdfViewer.ts  # PDF.js 封装
│       │   └── useWebSocket.ts  # WebSocket 流式连接
│       │
│       ├── components/          # 通用组件
│       │   ├── layout/
│       │   │   ├── AppShell.vue     # 整体网格布局
│       │   │   ├── TopBar.vue       # 顶栏
│       │   │   ├── Sidebar.vue      # 侧边导航
│       │   │   └── MainView.vue     # 主内容区
│       │   │
│       │   ├── common/
│       │   │   ├── HudCard.vue      # 切角卡片
│       │   │   ├── BtnCyber.vue     # Cyber 按钮
│       │   │   ├── ThemeSwitch.vue  # 主题切换按钮
│       │   │   ├── SearchInput.vue  # 搜索输入框
│       │   │   ├── ScoreBadge.vue   # 分数/评级徽章
│       │   │   ├── TagBadge.vue     # 标签（AI/LLM, SYSTEMS等）
│       │   │   └── LoadingState.vue # 加载状态
│       │   │
│       │   ├── papers/
│       │   │   ├── PaperCard.vue    # 论文卡片
│       │   │   ├── PaperGrid.vue    # 卡片网格
│       │   │   └── PaperFilter.vue  # 筛选/排序栏
│       │   │
│       │   ├── analysis/
│       │   │   ├── ScoreOverview.vue    # 4格评分概览
│       │   │   ├── ReviewPanel.vue      # 自动审查面板
│       │   │   ├── ImpactChart.vue      # 影响因子图表
│       │   │   ├── RelatedPapers.vue    # 相关论文
│       │   │   └── EvidenceList.vue     # 证据列表（v2.1）
│       │   │
│       │   ├── reader/
│       │   │   ├── PdfViewer.vue        # PDF.js 渲染
│       │   │   ├── ZoomControls.vue     # 缩放控件
│       │   │   ├── SelectionOverlay.vue # 选区高亮
│       │   │   └── IntelligencePanel.vue # 右侧分析面板
│       │   │
│       │   └── chat/
│       │       ├── ChatPanel.vue        # 对话面板
│       │       ├── ChatMessage.vue      # 消息气泡
│       │       ├── ChatInput.vue        # 输入框 + 选区上下文
│       │       └── QuickActions.vue     # 快捷操作按钮
│       │
│       └── views/               # 页面视图
│           ├── DashboardView.vue    # 仪表盘（对应 index.html）
│           ├── LibraryView.vue      # 论文库（对应 papers.html）
│           ├── ReaderView.vue       # 阅读器（对应 detail.html）
│           ├── AnalysisView.vue     # 分析报告（对应 analysis.html）
│           ├── AgentsView.vue       # Agent 监控
│           └── SettingsView.vue     # 设置
│
├── src-tauri/                   # Tauri 桌面壳
│   ├── Cargo.toml
│   ├── tauri.conf.json
│   ├── build.rs
│   ├── icons/
│   │   └── icon.ico
│   └── src/
│       ├── main.rs              # Tauri 入口
│       └── lib.rs               # Tauri commands (api_key存储等)
│
└── frontend_design/             # 保留原始设计参考
```

---

## 四、页面与路由设计

### 4.1 路由表

| 路由 | 视图 | 对应设计稿 | 后端API |
|------|------|-----------|---------|
| `/` | DashboardView | index.html | `/api/stats`, `/api/papers?limit=12` |
| `/library` | LibraryView | papers.html | `/api/papers` (分页+筛选) |
| `/reader/:paperId` | ReaderView | detail.html | `/api/paper/:id`, `/api/chat/*` |
| `/analysis/:paperId` | AnalysisView | analysis.html | `/api/paper/:id` (含分析结果) |
| `/agents` | AgentsView | -- | `/api/agents` |
| `/settings` | SettingsView | -- | `/api/settings` |

### 4.2 布局结构

```
┌─────────────────────────────────────────────────┐
│  TopBar (品牌 + 搜索 + 上传 + 主题切换 + 用户) │
├──────────┬──────────────────────────────────────┤
│          │                                       │
│ Sidebar  │         MainView (路由出口)          │
│  260px   │                                       │
│  导航栏   │  DashboardView / LibraryView / ...   │
│          │                                       │
└──────────┴──────────────────────────────────────┘
```

ReaderView 使用特殊布局（紧凑侧栏 60px + PDF + 分析面板）：
```
┌────┬────────────────────┬──────────────┐
│ 60 │   PDF Viewer       │  Intelligence │
│ px │   (PDF.js)         │  Panel 450px  │
│    │                    │              │
│ 图  │   [缩放控件]       │  摘要/发现    │
│ 标  │                    │  对话输入     │
│ 栏  │                    │              │
└────┴────────────────────┴──────────────┘
```

---

## 五、核心组件设计

### 5.1 设计系统组件

#### HudCard.vue
从 `styles.css` 的 `.hud-card` 提取，支持 props：
```vue
<HudCard :hoverable="true" :padding="24">
  <slot />
</HudCard>
```
- 保持 clip-path 切角效果
- backdrop-filter 毛玻璃
- hover 时边框变主色

#### BtnCyber.vue
从 `.btn-cyber` 提取：
```vue
<BtnCyber size="sm|md|lg" :icon="true" @click="...">
  TEXT
</BtnCyber>
```
- 切角按钮
- hover 反色填充
- 支持 icon-only 模式

#### ScoreBadge.vue
分析页评分展示：
```vue
<ScoreBadge label="OVERALL GRADE" value="A+" :score="98" color="green" />
```

### 5.2 业务组件

#### PaperCard.vue
论文卡片（Library 页核心组件）：
```vue
<PaperCard
  :paper="{ id, title, authors, year, category, categoryColor }"
  @read="goToReader"
  @download="downloadPdf"
/>
```
布局：
- 顶部：分类标签 + 更多菜单
- 中部：论文标题（Merriweather 字体）
- 底部：作者年份 + READ/下载按钮

#### ScoreOverview.vue
分析页 4 格评分概览：
```vue
<ScoreOverview :scores="{
  overall: { grade: 'A+', score: 98 },
  novelty: { label: 'High', detail: 'New Architecture' },
  validity: { label: 'Strong', detail: 'Experimental Data' },
  clarity: { label: 'Exc.', detail: 'Well Structured' }
}" />
```

#### PdfViewer.vue
基于 PDF.js 的阅读器：
- 渲染 PDF 页面到 canvas
- 支持选区（SelectionOverlay）
- 底部浮动缩放控件
- 选区数据传递给 ChatPanel

---

## 六、主题系统

### 6.1 CSS 变量

直接从 `frontend_design/styles.css` 提取到 `variables.css`：

```css
:root {
    --font-head: "Rajdhani", sans-serif;
    --font-body: "Inter", sans-serif;
    --font-serif: "Merriweather", serif;
    --radius-cut: 15px;
    --blur-val: 12px;

    /* Dark 主题（默认） */
    --bg-main: #0B0E14;
    --bg-panel: rgba(20, 26, 35, 0.7);
    --bg-panel-hover: rgba(30, 40, 50, 0.85);
    --c-primary: #00F2FF;
    --c-primary-dim: rgba(0, 242, 255, 0.15);
    --c-secondary: #00FF9D;
    --c-alert: #FF3E3E;
    --c-text-main: #FFFFFF;
    --c-text-muted: #94A3B8;
    --border-base: 1px solid rgba(255, 255, 255, 0.1);
    --border-accent: 1px solid rgba(0, 242, 255, 0.4);
}

[data-theme="light"] {
    --bg-main: #F3F4F6;
    --bg-panel: rgba(255, 255, 255, 0.85);
    --c-primary: #006064;
    /* ... */
}
```

### 6.2 主题切换

`useTheme` composable 读写 `localStorage` 和 `document.documentElement.dataset.theme`，与设计稿行为完全一致。

---

## 七、状态管理 (Pinia Stores)

### papers store
```typescript
interface PapersState {
  papers: Paper[]
  currentPaper: Paper | null
  loading: boolean
  filters: { category: string; sort: string; search: string }
  pagination: { page: number; pageSize: number; total: number }
}
```

### analysis store
```typescript
interface AnalysisState {
  currentAnalysis: AnalysisResult | null  // 含 ReadingNote + TechnicalAnalysis + FinalEvaluation
  analyzing: boolean
}
```

### chat store
```typescript
interface ChatState {
  sessions: ChatSession[]
  activeSession: ChatSession | null
  messages: ChatMessage[]
  currentSelection: PDFSelection | null
}
```

---

## 八、API 层设计

### 8.1 Axios 实例

```typescript
// api/client.ts
const api = axios.create({
  baseURL: 'http://localhost:8100/api',
  timeout: 30000,
})
```

开发时连接本地 FastAPI（端口 8100），Tauri 打包后通过 sidecar 自动启动后端。

### 8.2 WebSocket

PDF 对话使用 WebSocket 流式返回：
```typescript
// composables/useWebSocket.ts
// 连接 ws://localhost:8100/ws/chat/{sessionId}
// 接收 { type: 'chunk'|'reference'|'done', data: ... }
```

---

## 九、TypeScript 类型（对齐后端 Pydantic）

```typescript
// types/paper.ts
interface Paper {
  id: string
  title: string
  authors: string[]
  year: number
  abstract: string
  source: string
  pdf_url?: string
  category?: string
  tags: string[]
}

// types/analysis.ts
interface Evidence {
  content: string
  evidence_type: 'text'|'table'|'figure'|'formula'|'code'|'citation'|'section'
  location?: EvidenceLocation
  confidence: number
  snippet?: string
}

interface FinalEvaluation {
  final_score: number        // 1-10
  recommendation: 'MUST_READ'|'RECOMMENDED'|'OPTIONAL'|'SKIP'
  aggregated_scores: Record<string, AggregatedScore>
  score_breakdown: Record<string, any>
}
```

---

## 十、Tauri 桌面壳

### tauri.conf.json 关键配置
```json
{
  "productName": "PaperAgent",
  "version": "1.0.0",
  "identifier": "com.paperagent.app",
  "build": {
    "beforeDevCommand": "npm run dev",
    "devUrl": "http://localhost:5000",
    "beforeBuildCommand": "npm run build",
    "frontendDist": "../frontend/dist"
  },
  "app": {
    "windows": [{ "title": "PaperAgent", "width": 1280, "height": 800 }]
  }
}
```

### Rust 后端管理
Tauri sidecar 启动 Python FastAPI：
```rust
// src-tauri/src/main.rs
// 启动时 spawn python backend process
// 关闭时 graceful shutdown
```

Tauri commands 提供安全存储（API Key 等）。

---

## 十一、实施步骤

1. **初始化项目**: 在 `frontend/` 创建 Vite + Vue 3 + TypeScript 项目
2. **提取设计系统**: 将 `styles.css` 拆分为 CSS 变量 + 基础样式 + 组件样式
3. **搭建布局组件**: AppShell / TopBar / Sidebar / MainView
4. **实现通用组件**: HudCard / BtnCyber / ThemeSwitch 等
5. **实现页面**: Dashboard → Library → Reader → Analysis → Settings
6. **接入 API**: 配置 Axios，连接后端端点
7. **PDF 功能**: 集成 PDF.js，实现选区 + 对话
8. **初始化 Tauri**: 配置桌面壳，sidecar 管理 Python 进程
9. **联调测试**: 前后端联调，主题切换、PDF对话等完整流程

---

## 十二、验证方式

1. `npm run dev` 启动前端 → 浏览器访问 `localhost:5000` 可看到完整 UI
2. 同时启动后端 `uvicorn src.web.app:app --port 8100` → 前端可加载论文列表
3. 主题切换正常工作（Dark/Light）
4. PDF 阅读器可加载渲染 PDF
5. `npm run tauri dev` 可启动桌面窗口
