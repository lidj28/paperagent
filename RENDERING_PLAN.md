# PaperAgent 渲染系统优化计划

基于 Cherry-Studio 对比分析，制定以下优化路线图。

---

## 一、优先级分类

### P0 - 核心体验 (本周)
影响用户核心体验，必须优先实现。

| 任务 | 预估 | 影响 |
|------|------|------|
| 1. 错误边界组件 | 2h | 防止组件崩溃影响整个页面 |
| 2. Thinking 实时计时器 | 1h | 用户等待时有反馈 |
| 3. 图表渲染防抖 | 1h | 避免流式时频繁重渲染 |
| 4. PlantUML 重试逻辑 | 1h | 网络错误恢复 |

### P1 - 重要增强 (下周)
提升专业度和完整性。

| 任务 | 预估 | 影响 |
|------|------|------|
| 5. Tool 块统一 + 分组 | 4h | 工具调用展示更清晰 |
| 6. Tool 审批 UI | 2h | 支持需确认的工具 |
| 7. 代码块分屏视图 | 3h | 源码+预览并排 |
| 8. GFM Alerts | 2h | GitHub 风格提示框 |
| 9. 块进入动画 | 2h | 视觉流畅度 |

### P2 - 锦上添花 (后续)
增值功能，按需实现。

| 任务 | 预估 | 说明 |
|------|------|------|
| 10. 虚拟滚动 | 4h | 长对话性能 |
| 11. 平滑流式动画 | 3h | 打字机效果 |
| 12. 视频块 | 2h | 视频渲染支持 |
| 13. 翻译块 | 2h | 翻译结果展示 |
| 14. MathJax 备选 | 2h | 数学渲染备选引擎 |
| 15. Graphviz/DOT | 3h | 图渲染扩展 |

---

## 二、P0 详细设计

### 1. 错误边界组件
**文件**: `frontend/src/components/common/ErrorBoundary.vue`

```vue
<script setup lang="ts">
/**
 * Error Boundary Component
 * 捕获子组件渲染错误，防止整个应用崩溃
 */
import { ref, onErrorCaptured } from 'vue'

const props = defineProps<{
  fallbackMessage?: string
}>()

const error = ref<Error | null>(null)
const errorInfo = ref<string>('')

onErrorCaptured((err, instance, info) => {
  error.value = err
  errorInfo.value = info
  console.error('ErrorBoundary caught:', err, info)
  return false // 阻止错误继续传播
})

function retry() {
  error.value = null
  errorInfo.value = ''
}
</script>

<template>
  <div v-if="error" class="error-boundary">
    <div class="error-icon">
      <span class="material-symbols-outlined">error</span>
    </div>
    <div class="error-content">
      <h4>{{ fallbackMessage || '渲染出错' }}</h4>
      <p class="error-message">{{ error.message }}</p>
      <details v-if="errorInfo">
        <summary>详细信息</summary>
        <pre>{{ errorInfo }}</pre>
      </details>
    </div>
    <button class="retry-btn" @click="retry">
      <span class="material-symbols-outlined">refresh</span>
      重试
    </button>
  </div>
  <slot v-else />
</template>
```

**使用位置**:
- `BlockRenderer.vue` - 包裹每个块组件
- `MarkdownRenderer.vue` - 包裹整个渲染器
- `ChatPanel.vue` - 包裹消息列表

---

### 2. Thinking 实时计时器
**文件**: `frontend/src/components/chat/blocks/ThinkingBlock.vue`

**修改点**:
```typescript
// 添加计时器逻辑
const startTime = ref<number>(Date.now())
const elapsedMs = ref<number>(0)
let timer: number | null = null

onMounted(() => {
  if (props.isStreaming) {
    startTime.value = Date.now()
    timer = window.setInterval(() => {
      elapsedMs.value = Date.now() - startTime.value
    }, 100)
  }
})

onUnmounted(() => {
  if (timer) clearInterval(timer)
})

watch(() => props.isStreaming, (streaming) => {
  if (!streaming && timer) {
    clearInterval(timer)
    timer = null
  }
})

const elapsedDisplay = computed(() => {
  const seconds = (elapsedMs.value / 1000).toFixed(1)
  return `深度思考中 ${seconds}s`
})
```

**UI 变更**:
- 显示实时计时
- 添加脉冲动画
- 自动折叠选项

---

### 3. 图表渲染防抖
**文件**: `frontend/src/components/chat/MarkdownRenderer.vue`

**修改点**:
```typescript
// 添加防抖工具
function debounce<T extends (...args: any[]) => any>(
  fn: T,
  delay: number
): (...args: Parameters<T>) => void {
  let timer: number | null = null
  return (...args) => {
    if (timer) clearTimeout(timer)
    timer = window.setTimeout(() => fn(...args), delay)
  }
}

// 防抖版图表初始化
const debouncedInitMermaid = debounce(initMermaid, 300)
const debouncedInitPlantUML = debounce(initPlantUML, 500)

// 流式时使用防抖版
watch(
  () => renderedContent.value,
  async () => {
    await nextTick()
    if (props.isStreaming) {
      debouncedInitMermaid()
      debouncedInitPlantUML()
    } else {
      initMermaid()
      initPlantUML()
    }
  }
)
```

---

### 4. PlantUML 重试逻辑
**文件**: `frontend/src/components/chat/MarkdownRenderer.vue`

**修改点**:
```typescript
async function initPlantUML() {
  // ... existing code ...

  for (const el of plantumlElements) {
    // ... existing setup ...

    let retries = 3
    while (retries > 0) {
      try {
        const response = await fetch(url, {
          signal: AbortSignal.timeout(10000) // 10s 超时
        })
        if (!response.ok) throw new Error(`HTTP ${response.status}`)

        const svg = await response.text()
        // ... success handling ...
        break // 成功则退出重试循环

      } catch (e) {
        retries--
        if (retries === 0) {
          // 最终失败，显示重试按钮
          el.innerHTML = `
            <div class="plantuml-error">
              <span class="material-symbols-outlined">cloud_off</span>
              <span>加载失败</span>
              <button class="retry-plantuml-btn" data-code="${escapeAttr(code)}">
                <span class="material-symbols-outlined">refresh</span>
                重试
              </button>
            </div>`
        } else {
          // 等待后重试
          await new Promise(r => setTimeout(r, 1000))
        }
      }
    }
  }
}

// 添加重试按钮点击处理
function handleClick(e: MouseEvent) {
  // ... existing handlers ...

  const retryBtn = target.closest('.retry-plantuml-btn') as HTMLElement
  if (retryBtn) {
    e.preventDefault()
    const parent = retryBtn.closest('.plantuml-diagram')
    if (parent) {
      parent.classList.remove('rendered')
      parent.innerHTML = `<div class="plantuml-loading">...</div>`
      initPlantUML()
    }
  }
}
```

---

## 三、P1 详细设计

### 5. Tool 块统一 + 分组

**类型定义** (`frontend/src/types/message.ts`):
```typescript
// 统一 Tool 块类型
export interface ToolBlock extends BaseMessageBlock {
  type: MessageBlockType.TOOL
  toolId: string
  toolName: string
  arguments: Record<string, unknown>
  result?: unknown
  status: 'pending' | 'running' | 'success' | 'error' | 'cancelled'
  startTime?: number
  endTime?: number
  error?: string
}

// 工具组（用于连续工具调用）
export interface ToolGroup {
  id: string
  tools: ToolBlock[]
  activeToolId?: string
}
```

**新组件**: `frontend/src/components/chat/blocks/ToolBlockGroup.vue`
- 动画切换当前活动工具
- 展开/折叠工具列表
- 显示工具执行进度

---

### 6. Tool 审批 UI

**新组件**: `frontend/src/components/chat/blocks/ToolApproval.vue`
```vue
<template>
  <div class="tool-approval">
    <div class="approval-header">
      <span class="material-symbols-outlined">verified_user</span>
      <span>{{ toolName }} 需要确认</span>
    </div>
    <div class="approval-args">
      <JsonTreeViewer :data="arguments" :expand-depth="1" />
    </div>
    <div class="approval-actions">
      <button class="approve-btn" @click="$emit('approve')">
        <span class="material-symbols-outlined">check</span>
        允许执行
      </button>
      <button class="reject-btn" @click="$emit('reject')">
        <span class="material-symbols-outlined">close</span>
        拒绝
      </button>
    </div>
  </div>
</template>
```

---

### 7. 代码块分屏视图

**修改**: `frontend/src/components/chat/blocks/CodeBlock.vue`

添加视图模式:
- `source` - 仅源码
- `preview` - 仅预览 (HTML/SVG/图表)
- `split` - 左右分屏

```vue
<template>
  <div class="code-block" :class="[viewMode]">
    <div class="code-header">
      <!-- 视图切换按钮 -->
      <div class="view-toggle" v-if="hasPreview">
        <button :class="{ active: viewMode === 'source' }" @click="viewMode = 'source'">
          <span class="material-symbols-outlined">code</span>
        </button>
        <button :class="{ active: viewMode === 'split' }" @click="viewMode = 'split'">
          <span class="material-symbols-outlined">vertical_split</span>
        </button>
        <button :class="{ active: viewMode === 'preview' }" @click="viewMode = 'preview'">
          <span class="material-symbols-outlined">visibility</span>
        </button>
      </div>
    </div>

    <div class="code-content">
      <div class="source-pane" v-show="viewMode !== 'preview'">
        <pre><code v-html="highlightedCode"></code></pre>
      </div>
      <div class="preview-pane" v-show="viewMode !== 'source'" v-if="hasPreview">
        <component :is="previewComponent" :code="code" />
      </div>
    </div>
  </div>
</template>
```

---

### 8. GFM Alerts

**修改**: `frontend/src/components/chat/MarkdownRenderer.vue`

添加 blockquote 处理:
```typescript
renderer.blockquote = function(quote: string): string {
  // 检测 GFM Alert 语法: > [!NOTE], > [!WARNING], etc.
  const alertMatch = quote.match(/^\[!(NOTE|TIP|IMPORTANT|WARNING|CAUTION)\]/)
  if (alertMatch) {
    const type = alertMatch[1].toLowerCase()
    const content = quote.replace(/^\[!.*?\]\n?/, '')
    const icons: Record<string, string> = {
      note: 'info',
      tip: 'lightbulb',
      important: 'priority_high',
      warning: 'warning',
      caution: 'error'
    }
    return `<div class="gfm-alert gfm-alert-${type}">
      <div class="alert-title">
        <span class="material-symbols-outlined">${icons[type]}</span>
        <span>${type.charAt(0).toUpperCase() + type.slice(1)}</span>
      </div>
      <div class="alert-content">${content}</div>
    </div>`
  }
  return `<blockquote>${quote}</blockquote>`
}
```

---

## 四、实施顺序

```
Week 1 (P0):
├── Day 1-2: ErrorBoundary 组件 + 集成
├── Day 3: Thinking 计时器
├── Day 4: 图表防抖 + PlantUML 重试
└── Day 5: 测试验证

Week 2 (P1):
├── Day 1-2: Tool 块统一 + ToolBlockGroup
├── Day 3: Tool 审批 UI
├── Day 4: 代码块分屏视图
└── Day 5: GFM Alerts + 块动画

Week 3+ (P2):
├── 虚拟滚动
├── 平滑流式动画
├── 视频/翻译块
└── 其他增强
```

---

## 五、验收标准

### P0 验收
- [ ] 任意块组件抛错不影响其他块渲染
- [ ] Thinking 块显示实时秒数 (0.1s 精度)
- [ ] 流式时 Mermaid 不闪烁
- [ ] PlantUML 失败后可点击重试

### P1 验收
- [ ] 连续工具调用显示为分组卡片
- [ ] 需确认工具显示审批按钮
- [ ] HTML/SVG 代码块可分屏查看
- [ ] `> [!NOTE]` 语法正确渲染

### 性能基准
- 100 条消息页面 FPS ≥ 30
- 单条消息渲染 < 50ms
- 图表首次渲染 < 1s

---

## 六、风险与缓解

| 风险 | 缓解措施 |
|------|----------|
| ErrorBoundary 捕获不全 | 多层嵌套 + 全局错误处理 |
| 防抖导致图表延迟 | 调整延迟参数，非流式时立即渲染 |
| Tool 块迁移兼容性 | 保留旧类型支持，渐进迁移 |
| 动画影响性能 | 使用 CSS 动画，避免 JS 动画 |
