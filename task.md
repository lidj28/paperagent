基于以下信息，设计一个详细的 MCP 系统整改实现方案。

## 背景
PaperAgent 项目的 MCP 系统需要对齐 Cherry Studio 的实现。当前的实现过于简单，需要系统性整改。

## 当前代码结构
- 后端 MCP: src/services/mcp/ (client.py, config.py, manager.py, adapter.py)
- 前端 MCP: frontend/src/stores/mcp.ts, frontend/src/api/mcp.ts
- API 路由: src/web/mcp_routes.py
- 配置文件: data/mcp.json

## Cherry Studio 实现分析

### 1. 工具命名规范
- 格式: `mcp__{server}__{tool}`（双下划线）
- 转换: toCamelCase 清洗服务器名和工具名
- 最大长度: 63字符
- 碰撞检测: 重名工具自动追加数字后缀

### 2. Prompt Tool Use 插件
XML 格式:
```xml
<tool_use>
  <name>search</name>
  <arguments>{"query": "browser"}</arguments>
</tool_use>

<tool_use_result>
  <name>search</name>
  <result>result_content</result>
</tool_use_result>
```
关键组件:
- TagExtractor: 流式状态机识别标签
- defaultParseToolUse(): 正则解析 XML
- ToolExecutor: 执行解析出的工具
- StreamEventManager: 管理流生命周期

### 3. 传输协议
- stdio: StdioClientTransport - 子进程通信
- SSE: SSEClientTransport - Server-Sent Events
- StreamableHTTP: StreamableHTTPClientTransport - 流式HTTP
- InMemory: InMemoryTransport - 内存传输（内置服务器）

### 4. Hub 架构
- search(query, limit): 搜索所有活跃服务器的工具，返回 JS 函数签名
- exec(code): 在 Worker 线程执行 JavaScript 调用工具
- 工具函数名映射: generateMcpToolFunctionName('github', 'search_issues') → 'github_searchIssues'
- toolFunctionNameToIdMap 维护函数名到 serverId+toolName 的映射

### 5. 缓存机制
- 工具列表缓存: 5分钟 TTL
- Hub 工具缓存: 1分钟 TTL
- 资源缓存: 30分钟 TTL

### 6. 取消机制
- activeToolCalls: Map<string, AbortController>
- 工具调用时创建 AbortController，传递 abortSignal
- abortTool(callId) 触发取消
- Hub Runtime 中级联取消所有活跃调用

### 7. 日志机制
- ServerLogBuffer: 环形缓冲区，每服务器最多 200 条
- 日志级别: debug/info/warn/error/stderr/stdout
- 敏感字段(token, apiKey)标记为 <redacted>

## 当前实现的问题
1. 工具命名: 使用单下划线 `mcp_{server}_{tool}`，无 camelCase 清洗
2. 无 Prompt Tool Use: 仅依赖原生 tool-calling
3. 仅 stdio 传输: transport 字段未实际使用
4. Hub 映射简单: 未使用 serverId，映射不完整
5. 无缓存: 每次请求都重新获取工具列表
6. 无取消机制: 工具调用无法中断
7. 简单日志: 无环形缓冲区，无日志推送

## 设计要求
1. 保持后端使用 Python FastAPI
2. 保持前端使用 Vue 3 + Pinia
3. 分阶段实施，每阶段可独立验证
4. 优先级: 工具命名 > Prompt Tool Use > 传输协议 > Hub > 缓存/取消/日志

请设计一个详细的实现方案，包括:
1. 各模块的修改内容
2. 新增文件和类
3. 接口设计
4. 验证方法