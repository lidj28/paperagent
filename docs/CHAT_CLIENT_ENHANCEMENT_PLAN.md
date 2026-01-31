# PaperAgent 聊天客户端增强计划

> 参考 Cherry Studio 实现，规划 PDF Chat 客户端的增强路径

## 当前状态

### 已实现 ✅
- [x] 基础消息发送/接收
- [x] SSE 流式响应
- [x] 直连 LLM API 模式 (useDirectAi)
- [x] PDF 上下文传递 (`/api/pdf-chat/sessions/{id}/text`)
- [x] 完整 Markdown 渲染 (代码高亮 highlight.js + KaTeX + Mermaid + GFM alerts)
- [x] 模型选择器
- [x] 会话管理 (创建/删除/重命名)
- [x] 消息块系统架构 (BlockRenderer + 9种块类型)
- [x] TextBlock - 使用 MarkdownRenderer 完整渲染
- [x] ThinkingBlock - 可折叠思考过程
- [x] CodeBlock - 代码高亮+复制+HTML预览
- [x] ToolCallBlock - 工具调用状态展示
- [x] ToolResultBlock - 工具结果展示
- [x] ErrorBlock - 错误信息
- [x] CitationBlock - 引用块
- [x] WebSearchBlock - 搜索结果
- [x] ImageBlock - 图片预览

### 待改进 ⚠️
- [ ] 输入区工具栏不够丰富
- [ ] 缺少斜杠命令 (/summarize, /translate等)
- [ ] 工具调用审批交互待完善
- [ ] 无消息编辑功能
- [ ] 无导出功能
- [ ] 知识库搜索未集成到聊天

### 已修复的Bug 🐛
- [x] PDF页数统计为0 (doc.close()后再取len)
- [x] useChat.ts 工具参数JSON解析类型错误
- [x] TextBlock 使用简单marked渲染 → 改用MarkdownRenderer

---

## 增强计划

### Phase 1: 消息系统增强 (P0) - 基本完成 ✅

#### 1.1 完善消息块类型
```
目标: 支持多种内容块的渲染和交互

已实现块类型:
├── TextBlock         ✅ 完整Markdown渲染
├── ThinkingBlock     ✅ 可折叠的思考过程展示
├── ToolCallBlock     ✅ 工具调用展示
├── ToolResultBlock   ✅ 工具结果
├── ErrorBlock        ✅ 错误信息
├── CitationBlock     ✅ 引用块（跳转PDF位置）
├── WebSearchBlock    ✅ 搜索结果展示
├── CodeBlock         ✅ 代码高亮+操作
└── ImageBlock        ✅ 图片预览

参考文件:
- cherry-studio/src/renderer/src/pages/home/Messages/Blocks/
```

**任务清单:**
- [x] 创建 `ThinkingBlock.vue` - 可折叠的思考过程展示
- [x] 创建 `ToolCallBlock.vue` - 工具调用状态和结果
- [x] 增强 `BlockRenderer.vue` - 支持新块类型路由
- [x] TextBlock使用MarkdownRenderer统一渲染
- [ ] 添加块折叠/展开动画 (motion)

#### 1.2 消息操作增强 - 部分完成
```
目标: 完善消息的交互操作

已有:
├── 复制消息      ✅
├── 重新生成      ✅
└── 清空对话      ✅

待实现:
├── 编辑消息
├── 删除单条消息
└── 导出单条消息
```

**任务清单:**
- [x] 基础复制功能
- [x] 重新生成逻辑
- [ ] 创建 `MessageEditor.vue` - 内联编辑器
- [ ] 添加复制反馈动画
- [ ] 创建 `ToolCallBlock.vue` - 工具调用状态和结果
- [ ] 增强 `BlockRenderer.vue` - 支持新块类型路由
- [ ] 添加块折叠/展开动画

#### 1.2 消息操作增强
```
目标: 完善消息的交互操作

功能:
├── 复制 (纯文本/Markdown)
├── 编辑消息
├── 重新生成
├── 删除确认
├── 导出单条消息
└── 分支对话（可选）

参考文件:
- cherry-studio/src/renderer/src/pages/home/Messages/MessageMenubar.tsx
- cherry-studio/src/renderer/src/pages/home/Messages/MessageEditor.tsx
```

**任务清单:**
- [ ] 创建 `MessageActions.vue` - 消息操作菜单
- [ ] 创建 `MessageEditor.vue` - 内联编辑器
- [ ] 实现重新生成逻辑
- [ ] 添加复制反馈动画

---

### Phase 2: 输入区增强 (P0)

#### 2.1 增强输入工具栏
```
目标: 提供丰富的输入辅助功能

工具按钮:
├── 附件上传 (已有)
├── 知识库搜索
├── Web 搜索开关
├── 扩展思考开关
├── 快捷短语/模板
├── 清空上下文
└── 模型切换 (@mention)

参考文件:
- cherry-studio/src/renderer/src/pages/home/Inputbar/tools/
```

**任务清单:**
- [ ] 创建 `InputToolbar.vue` - 工具栏容器
- [ ] 创建 `WebSearchToggle.vue` - Web搜索开关
- [ ] 创建 `ThinkingToggle.vue` - 扩展思考开关
- [ ] 创建 `QuickPhrases.vue` - 快捷短语面板
- [ ] 添加键盘快捷键支持

#### 2.2 斜杠命令 (Slash Commands)
```
目标: 通过 /command 快速触发功能

命令列表:
├── /summarize   - 总结文档
├── /translate   - 翻译
├── /explain     - 解释选中内容
├── /search      - 搜索文档
├── /export      - 导出对话
└── /clear       - 清空对话

参考文件:
- cherry-studio/src/renderer/src/pages/home/Inputbar/tools/slashCommandsTool.tsx
```

**任务清单:**
- [ ] 创建 `SlashCommands.vue` - 命令面板
- [ ] 实现命令解析和执行
- [ ] 添加命令补全提示

---

### Phase 3: 工具调用 UI (P1)

#### 3.1 工具调用展示
```
目标: 清晰展示工具调用过程和结果

组件:
├── ToolCallCard     - 工具调用卡片
├── ToolApproval     - 工具审批按钮
├── ToolResult       - 工具结果展示
└── ToolProgress     - 执行进度

参考文件:
- cherry-studio/src/renderer/src/pages/home/Messages/Tools/
```

**任务清单:**
- [ ] 创建 `ToolCallCard.vue` - 工具调用卡片
- [ ] 创建 `ToolApproval.vue` - 审批交互
- [ ] 创建专用工具展示组件 (WebSearch, CodeExec等)

#### 3.2 MCP 工具集成
```
目标: 支持 MCP 服务器工具

功能:
├── MCP 工具列表
├── 工具调用权限
├── 工具结果渲染
└── 错误处理

参考文件:
- cherry-studio/src/renderer/src/pages/home/Inputbar/tools/mcpToolsTool.tsx
```

---

### Phase 4: 知识库集成 (P1)

#### 4.1 知识库搜索
```
目标: 在对话中引用知识库内容

功能:
├── 知识库选择器
├── 相关内容搜索
├── 引用插入
└── 引用跳转

参考文件:
- cherry-studio/src/renderer/src/pages/home/Inputbar/KnowledgeBaseInput.tsx
- cherry-studio/src/renderer/src/pages/knowledge/
```

**任务清单:**
- [ ] 创建 `KnowledgeSearch.vue` - 知识库搜索面板
- [ ] 实现 RAG 搜索 API
- [ ] 添加引用块渲染

---

### Phase 5: UI 精细化 (P2)

#### 5.1 Markdown 渲染增强
```
目标: 提升渲染质量和交互性

增强:
├── Shiki 代码高亮（流式友好）
├── 代码块操作（复制/运行/保存）
├── 表格增强
├── 引用工具提示
└── 图片预览/缩放

参考文件:
- cherry-studio/src/renderer/src/pages/home/Markdown/
- cherry-studio/src/renderer/src/services/ShikiStreamService.ts
```

**任务清单:**
- [ ] 集成 Shiki 替换 highlight.js
- [ ] 创建 `CodeBlockActions.vue` - 代码块操作
- [ ] 添加图片预览模态框

#### 5.2 主题与布局
```
目标: 提供个性化体验

功能:
├── 深色/浅色主题切换
├── 消息气泡样式选项
├── 字体大小调节
├── 布局模式（紧凑/舒适）

参考文件:
- cherry-studio/src/renderer/src/context/ThemeProvider.tsx
```

**任务清单:**
- [ ] 完善 CSS 变量系统
- [ ] 创建主题设置面板
- [ ] 添加布局选项

---

### Phase 6: 会话管理增强 (P2)

#### 6.1 会话历史与搜索
```
目标: 方便查找历史对话

功能:
├── 全局消息搜索
├── 会话过滤（时间/标签）
├── 会话置顶/归档
└── 批量操作

参考文件:
- cherry-studio/src/renderer/src/pages/history/
```

**任务清单:**
- [ ] 创建 `HistorySearch.vue` - 历史搜索
- [ ] 添加会话标签功能
- [ ] 实现批量删除

#### 6.2 导出与分享
```
目标: 支持多种导出格式

格式:
├── Markdown
├── PDF
├── HTML
├── JSON（备份）

参考文件:
- cherry-studio/src/renderer/src/utils/export.ts
```

**任务清单:**
- [ ] 创建 `ExportDialog.vue` - 导出对话框
- [ ] 实现各格式导出逻辑

---

## 技术架构

### 组件结构
```
frontend/src/components/
├── chat/
│   ├── blocks/           # 消息块组件
│   │   ├── BlockRenderer.vue
│   │   ├── TextBlock.vue
│   │   ├── ThinkingBlock.vue
│   │   ├── ToolCallBlock.vue
│   │   ├── CodeBlock.vue
│   │   ├── CitationBlock.vue
│   │   └── ImageBlock.vue
│   ├── input/            # 输入区组件
│   │   ├── ChatInput.vue
│   │   ├── InputToolbar.vue
│   │   ├── SlashCommands.vue
│   │   └── AttachmentPreview.vue
│   ├── message/          # 消息组件
│   │   ├── Message.vue
│   │   ├── MessageContent.vue
│   │   ├── MessageActions.vue
│   │   └── MessageEditor.vue
│   ├── tools/            # 工具UI组件
│   │   ├── ToolCallCard.vue
│   │   ├── ToolApproval.vue
│   │   └── WebSearchResult.vue
│   └── MarkdownRenderer.vue
├── pdf/
│   ├── ChatPanel.vue     # 主面板
│   └── PdfViewer.vue
└── pdf-chat/
    ├── session/          # 会话管理
    └── layout/           # 布局组件
```

### 状态管理
```
frontend/src/stores/
├── messages.ts      # 消息状态
├── providers.ts     # 提供商配置
├── tools.ts         # 工具状态
├── knowledge.ts     # 知识库状态
└── settings.ts      # 用户设置
```

### Composables
```
frontend/src/composables/
├── useChat.ts           # 核心聊天逻辑
├── useBlocks.ts         # 消息块解析
├── useSlashCommands.ts  # 斜杠命令
├── useToolCalls.ts      # 工具调用
└── useExport.ts         # 导出功能
```

---

## 优先级与时间线

| 阶段 | 内容 | 优先级 | 预估周期 |
|------|------|--------|----------|
| P1.1 | 消息块类型完善 | P0 | 1周 |
| P1.2 | 消息操作增强 | P0 | 0.5周 |
| P2.1 | 输入工具栏 | P0 | 1周 |
| P2.2 | 斜杠命令 | P1 | 0.5周 |
| P3 | 工具调用UI | P1 | 1周 |
| P4 | 知识库集成 | P1 | 1周 |
| P5.1 | Markdown增强 | P2 | 1周 |
| P5.2 | 主题布局 | P2 | 0.5周 |
| P6 | 会话管理 | P2 | 1周 |

**总计: 约 7-8 周**

---

## 关键依赖

### 新增 npm 包
```json
{
  "shiki": "^1.0.0",           // 代码高亮
  "motion": "^11.0.0",         // 动画
  "tiptap": "^2.0.0",          // 富文本编辑（可选）
  "lucide-vue-next": "^0.300"  // 图标库（可选）
}
```

### 后端 API 需求
- `GET /api/sessions/{id}/search` - 会话内搜索
- `POST /api/knowledge/search` - 知识库搜索
- `GET /api/tools` - 可用工具列表
- `POST /api/export` - 导出对话

---

## 参考实现

### Cherry Studio 关键路径
```
cherry-studio/src/renderer/src/
├── pages/home/
│   ├── Messages/           # 消息系统 (参考核心)
│   │   ├── Blocks/         # 消息块
│   │   ├── Tools/          # 工具展示
│   │   └── *.tsx           # 消息组件
│   ├── Inputbar/           # 输入区 (参考核心)
│   │   ├── tools/          # 工具按钮
│   │   └── *.tsx           # 输入组件
│   └── Markdown/           # Markdown渲染
├── services/               # 服务层
│   ├── ShikiStreamService.ts
│   └── StreamProcessingService.ts
└── hooks/                  # 自定义Hooks
```

---

## 下一步行动

1. **立即**: 修复 PDF 页数统计 Bug ✅
2. **本周**: 完善 ThinkingBlock 和 ToolCallBlock
3. **下周**: 增强输入工具栏
4. **后续**: 按优先级推进各阶段

---

*文档版本: v1.0*
*创建时间: 2026-01-30*
*参考: Cherry Studio v1.2.x*
