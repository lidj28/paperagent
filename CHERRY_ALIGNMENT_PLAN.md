# Cherry Studio 对齐改进计划（严格版）

> 目标：在不改变现有业务功能的前提下，将 PaperAgent 的 MCP/工具调用与 Cherry Studio 的“智能、可控、可观测”体验对齐。
> 输出：明确系统差异、改进点、分阶段里程碑、验收标准与测试清单。

---

## 0. 基线结论（Cherry Studio 的核心系统要点）

来自本地 `d:/paperagent/cherry-studio` 代码与文档：

1. **分层架构清晰**
   - SDK 适配层只做协议转换，不处理工具/思考标签。
   - 中间件层负责工具调用/think/websearch 等“语义”处理。
   - UI 层只消费标准化的 Chunk 流。
   - 参考：`cherry-studio/src/renderer/src/aiCore/AI_CORE_DESIGN.md`

2. **工具调用从文本流彻底分离**
   - `ToolUseExtractionMiddleware` 从文本流中解析 `<tool_use>` 并抑制其内容，避免 JSON/工具回显泄漏。
   - 参考：`cherry-studio/src/renderer/src/aiCore/legacy/middleware/feat/ToolUseExtractionMiddleware.ts`

3. **工具执行链路统一与递归控制**
   - `McpToolChunkMiddleware` 负责工具执行、结果回注、递归调用、并发与最大深度控制。
   - 参考：`cherry-studio/src/renderer/src/aiCore/legacy/middleware/core/McpToolChunkMiddleware.ts`

4. **插件化 Prompt Tool Use**
   - Prompt Tool Use 插件统一注入系统提示、处理工具调用模式切换。
   - 参考：`cherry-studio/src/renderer/src/aiCore/plugins/PluginBuilder.ts`

---

## 1. 我们当前系统的不足（需要改进）

1. **缺少统一的 Chunk 中间件流水线**
   - 目前工具调用逻辑集中在 `src/services/pdf_chat.py` 的业务函数内，文本流与工具流混杂。

2. **工具结果与 UI 绑定不可靠**
   - 前端 `frontend/src/components/pdf/ChatPanel.vue` 以“最后一个 running 工具块”匹配结果，无法保证并发/乱序下正确对应。

3. **Prompt Tool Use 仍依赖后处理清洗**
   - 目前通过 `_strip_tool_result_leaks` 做文本清洗，属于补救逻辑，稳定性不如 Cherry 的“解析阶段抑制”。

4. **工具调用链路可观测性不足**
   - 缺少统一的 call_id 贯通、事件记录、链路跟踪，排障成本高。

---

## 2. 严格实施计划（分阶段里程碑）

### 阶段 A：规范化事件与 call_id 贯通（基础稳固）

**目标**：让工具调用与工具结果在前后端可一一对应，杜绝串结果。

任务：
1. 后端在 `tool_call` / `tool_result` 事件中附带 `call_id`（使用适配器返回的 id 或自生成 UUID）。
2. 前端 `ChatPanel.vue` 按 `call_id` 精确更新对应 block，不再“找最后一个 running”。
3. 更新消息块保存 API，确保 `toolCallId` 持久化并可回放。

验收标准：
- 并发两个工具调用时，结果不会错位。
- 刷新页面后，工具块与结果完整恢复。

涉及文件：
- `src/services/pdf_chat.py`
- `frontend/src/components/pdf/ChatPanel.vue`
- `frontend/src/types/message.ts`
- `frontend/src/api/pdfChat.ts`

---

### 阶段 B：流式解析阶段分离工具标签（消除 JSON 泄漏根因）

**目标**：在“生成阶段”彻底分离文本与工具标签，避免工具 JSON 回显污染正文。

任务：
1. 抽出“工具标签解析器”成为独立模块（类似 Cherry 的 ToolUseExtractionMiddleware）。
2. 在流式响应层面过滤 `<tool_use>` / `<tool_use_result>` 内容，且当工具调用发生时抑制后续文本流。
3. 移除后处理清洗逻辑（或仅保留作为 fallback）。

验收标准：
- 任何工具调用路径（native / prompt tool use）正文不出现 JSON / tool tag。
- 工具块内容仍可在 UI 正常展示与回溯。

涉及文件：
- `src/services/mcp/prompt_tool_use/*`
- `src/services/pdf_chat.py`

---

### 阶段 C：统一“工具调用中间件”执行链路

**目标**：形成统一的“工具调用执行器”，接收标准化 tool_call 事件并负责执行、回注、递归。

任务：
1. 抽象出 `ToolExecutionPipeline`（后端）：
   - 接收 tool_call -> 执行 -> tool_result -> 递归生成下一轮。
2. 统一 native tool calling 与 prompt tool use 的处理流程。
3. 加入最大递归深度和并发限制（类似 Cherry 的 MAX_TOOL_RECURSION_DEPTH）。

验收标准：
- 同样的工具链路在 native 与 prompt 模式下表现一致。
- 递归深度可配置且可观察。

涉及文件：
- `src/services/pdf_chat.py`
- `src/services/mcp/manager.py`

---

### 阶段 D：插件化工具提示与策略配置

**目标**：将提示注入与工具策略统一配置化，避免散落逻辑。

任务：
1. 将 hub / prompt tool use 的系统提示统一收口（配置化）。
2. 增加“是否显示工具原始结果”的开关（默认关闭）。
3. 增加 Debug 模式下的“工具回显”可选展示。

验收标准：
- 正常模式不显示 JSON，Debug 模式可一键开启。
- 同一策略适用于 auto 与 manual 模式。

涉及文件：
- `src/services/mcp/hub/prompts.py`
- `src/services/mcp/prompt_tool_use/formatter.py`

---

## 3. 统一验收清单（必须全通过）

1. **工具调用不串结果**
   - 并发 2 次工具调用，UI 结果对应正确。

2. **无 JSON 泄漏**
   - 问“纽约时间几点”，最终回答不含 exec/search JSON。

3. **刷新后工具块完整保留**
   - 刷新页面后工具块/结果仍存在。

4. **Auto/Manual 模式一致**
   - auto 模式能自动 search+exec；
   - manual 模式仅使用选中工具，不误调用。

5. **中断与重试可用**
   - stop / regenerate 不丢块、不重复输出。

---

## 4. 风险与回退策略

- 风险：抽象中间件可能影响现有调用路径  
  回退：保留现有执行逻辑作为 fallback，并可通过配置开关切换。

- 风险：call_id 贯通涉及前后端 schema 变更  
  回退：兼容旧字段（无 call_id）时仍用旧逻辑匹配。

---

## 5. 测试与验证计划

1. **功能测试**
   - 纽约时间 / 天气 / 翻译等工具调用。
   - 并发触发两个工具调用（同一消息中）。

2. **回归测试**
   - 无工具模式聊天正常。
   - Prompt Tool Use 模式仍可正常调用。

3. **稳定性测试**
   - 重复 regenerate 5 次，工具块与正文不异常。

---

## 6. 输出承诺（最终交付物）

- 代码改动说明（diff summary）
- 变更点清单（含影响范围）
- 测试结果记录
- 可选：对齐 Cherry Studio 的“行为差异表”

