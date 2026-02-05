# MCP 全面改进计划

## 现状总结

### 已确认的 Bug
- `src/services/mcp/hub/bridge.py:79` 使用 `mcp_{server}_{tool}`（单下划线），而 `naming.py` 定义 `mcp__{server}__{tool}`（双下划线）。导致 Hub exec 工具调用全部失败。

### 后端: 功能已实现但未接入执行管线
1. **Telemetry** - span 跟踪完整，但 `adapter.py` execute() 从未创建 span → 遥测仪表盘空数据
2. **Permissions** - auto/ask/deny 权限系统完整，但 `mcp_routes.py` call_tool 未做权限检查 → 权限形同虚设
3. **Cancellation** - Token/Task 系统完整，但执行时不创建 task 不传 token → 取消无效
4. **Prompt Tool Use** - parser/formatter/extractor 齐全，但 `pdf_chat.py` 从未调用 → 不支持 tool-calling 的模型无法使用 MCP

### 前端: 缺少后端功能对应的 UI
- 无 Permissions/Approvals/Tasks 管理界面
- McpSettings.vue 纯本地状态，不持久化
- services/mcp/index.ts 空文件
- ToolsBrowser 无搜索/过滤
- 无实时状态更新

---

## Phase 1: Hub 命名 Bug 修复

**目标**: 修复 Hub exec 工具调用完全失效的问题

### 修改文件
| 文件 | 改动 |
|------|------|
| `src/services/mcp/hub/bridge.py` | 第 79 行：改用 `generate_mcp_tool_name(server_name, tool_name)` 替代硬编码的 `mcp_{server}_{tool}` |

### 验证
1. 启动 Playwright MCP server
2. Hub search 搜索 `browser`
3. Hub exec 调用返回的函数
4. 确认工具成功执行（之前会报 Unknown tool）

---

## Phase 2: 遥测集成

**目标**: 接入 telemetry span，让仪表盘有真实数据

### 修改文件
| 文件 | 改动 |
|------|------|
| `src/services/mcp/adapter.py` | execute() 中：开始时创建 span，成功时 finish(SUCCESS)，异常时 finish(ERROR) |
| `src/services/mcp/manager.py` | call_tool() 中确保 telemetry 实例已初始化 |

### 验证
1. 执行任意 MCP 工具
2. `GET /api/mcp/telemetry/stats` → total_calls > 0
3. `GET /api/mcp/telemetry/spans` → 有 span 记录

---

## Phase 3: 权限检查集成

**目标**: 工具调用前强制执行权限策略

### 修改文件
| 文件 | 改动 |
|------|------|
| `src/web/mcp_routes.py` | call_tool 端点：添加权限检查 → deny 返回 403，ask 返回 202+request_id |
| `src/services/mcp/hub/bridge.py` | call_tool() 中同样检查权限 |
| `src/services/pdf_chat.py` | 工具执行循环中检查权限，ask 时 yield 特殊事件 |
| `src/web/mcp_routes.py` | 新增 `POST /approvals/{id}/wait` 长轮询端点 |

### 验证
1. `PUT /api/mcp/permissions/playwright/browser_snapshot` → `{level: "deny"}`
2. 调用该工具 → 403 Forbidden
3. 改为 `ask` → 调用返回 202
4. `POST /approvals/{id}/approve` → 工具执行成功

---

## Phase 4: 取消机制集成

**目标**: Cancel API 能真正中止运行中的工具

### 修改文件
| 文件 | 改动 |
|------|------|
| `src/services/mcp/adapter.py` | execute() 创建 TaskInfo + CancellationToken，包裹实际调用 |
| `src/services/mcp/manager.py` | call_tool() 接受可选 task_id，传递给 adapter |
| `src/web/mcp_routes.py` | call_tool 响应中返回 task_id |

### 验证
1. 调用耗时较长的工具 → 获取 task_id
2. `POST /api/mcp/tasks/{task_id}/cancel`
3. 确认任务状态变为 cancelled，工具停止执行

---

## Phase 5: 前端服务层 + 设置持久化

**目标**: 建立前端 MCP 服务层，实现设置前后端闭环

### 修改文件
| 文件 | 改动 |
|------|------|
| `frontend/src/services/mcp/index.ts` | 实现 MCPService 类：封装 API、状态轮询、设置管理 |
| `frontend/src/stores/mcp.ts` | 添加 settings/permissions/approvals/tasks 状态和 actions |
| `frontend/src/components/mcp/McpSettings.vue` | 连接 store，save 时调用后端 API |
| `frontend/src/api/mcp.ts` | 添加 settings GET/POST API 函数（如需要） |
| `src/web/mcp_routes.py` | 新增 `GET/POST /api/mcp/settings` 端点 |
| `src/services/mcp/config.py` | 添加 settings 模型和持久化 |

### 验证
1. 修改设置 → 保存
2. 刷新页面 → 设置保留
3. 后端配置文件中可见设置

---

## Phase 6: 权限/审批/任务 UI

**目标**: 后端已有的权限、审批、任务功能全部有前端对应 UI

### 新建文件
| 文件 | 内容 |
|------|------|
| `frontend/src/components/mcp/McpPermissions.vue` | 按 server/tool 显示权限，支持设置 auto/ask/deny |
| `frontend/src/components/mcp/McpApprovals.vue` | 待审批列表、approve/reject 按钮、审批历史 |
| `frontend/src/components/mcp/McpTasks.vue` | 活跃/历史任务列表、取消按钮、状态显示 |

### 修改文件
| 文件 | 改动 |
|------|------|
| `frontend/src/views/McpView.vue` | 添加 Permissions/Tasks tab，引入新组件 |
| `frontend/src/stores/mcp.ts` | 添加 permissions/approvals/tasks 相关 actions |

### 验证
1. MCP 页面新增 Permissions tab → 显示所有工具的权限
2. 设置某工具为 "ask" → 触发工具调用 → Approvals 中出现审批请求
3. 点击 Approve → 工具执行 → Tasks 中显示已完成任务
4. 点击 Cancel → 任务被取消

---

## Phase 7: Prompt Tool Use 集成

**目标**: 不支持原生 tool-calling 的模型也能使用 MCP 工具

### 修改文件
| 文件 | 改动 |
|------|------|
| `src/services/pdf_chat.py` | 新增 `_generate_with_prompt_tools()` 方法：用 format_tools_prompt 注入系统提示，用 StreamingTagExtractor 解析流式输出中的 `<tool_use>` 标签，执行工具后注入 format_tool_result 继续生成 |
| `src/services/pdf_chat.py` | `_check_provider_tools_support()` 返回 `(native, prompt)` 而非单一 bool，不支持原生 tool-calling 时走 prompt 路径 |

### 验证
1. 配置一个不支持 tool-calling 的 provider（如某些国内 LLM API）
2. 开启 MCP 模式
3. 提问需要工具的问题
4. LLM 生成 `<tool_use>` XML → 系统解析执行 → 结果注入 → LLM 继续回答

---

## Phase 8: 前端增强 - 实时状态 + 工具搜索 + 批量操作

**目标**: 完善前端用户体验

### 修改文件
| 文件 | 改动 |
|------|------|
| `src/web/mcp_routes.py` | 新增 `GET /api/mcp/events` SSE 端点推送事件 |
| `frontend/src/stores/mcp.ts` | 添加 EventSource 连接、处理实时事件 |
| `frontend/src/components/mcp/ToolsBrowser.vue` | 添加搜索框 + 服务器过滤下拉 + 分类标签 |
| `frontend/src/components/mcp/ServerCard.vue` | 实时状态指示灯、工具禁用/启用开关 |
| `frontend/src/views/McpView.vue` | 添加 "Start All" / "Stop All" 批量按钮 |

### 新建文件（可选）
| 文件 | 内容 |
|------|------|
| `frontend/src/components/mcp/ResourceViewer.vue` | 资源查看器：语法高亮、折叠、复制 |

### 验证
1. 工具搜索框输入关键词 → 实时过滤
2. 启动服务器 → 状态自动更新（无需手动刷新）
3. "Start All" → 所有启用的服务器并行启动
4. 工具禁用开关 → 工具不再注入 LLM

---

## 依赖关系

```
Phase 1 (Bug修复) ← 最高优先级
  ↓
Phase 2 (遥测)
  ↓
Phase 3 (权限) ──→ Phase 6 (权限UI)
  ↓                    ↓
Phase 4 (取消) ──→ Phase 6 (任务UI)
  ↓
Phase 5 (前端服务层) ──→ Phase 8 (前端增强)

Phase 7 (Prompt Tool Use) ← 独立，可并行
```

## 核心文件清单

### 后端修改
- `src/services/mcp/hub/bridge.py` - Phase 1
- `src/services/mcp/adapter.py` - Phase 2, 4
- `src/services/mcp/manager.py` - Phase 2, 4
- `src/web/mcp_routes.py` - Phase 3, 4, 5, 8
- `src/services/mcp/config.py` - Phase 5
- `src/services/pdf_chat.py` - Phase 3, 7

### 前端修改
- `frontend/src/services/mcp/index.ts` - Phase 5
- `frontend/src/stores/mcp.ts` - Phase 5, 6, 8
- `frontend/src/components/mcp/McpSettings.vue` - Phase 5
- `frontend/src/components/mcp/ToolsBrowser.vue` - Phase 8
- `frontend/src/components/mcp/ServerCard.vue` - Phase 8
- `frontend/src/views/McpView.vue` - Phase 6, 8

### 前端新建
- `frontend/src/components/mcp/McpPermissions.vue` - Phase 6
- `frontend/src/components/mcp/McpApprovals.vue` - Phase 6
- `frontend/src/components/mcp/McpTasks.vue` - Phase 6
- `frontend/src/components/mcp/ResourceViewer.vue` - Phase 8（可选）
