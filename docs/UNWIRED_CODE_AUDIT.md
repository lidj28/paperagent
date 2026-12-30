# PaperAgent 全项目未接入代码清理与验收

2026-12-29 · Windows 工作区

## 本次下线的页面和接口

设置页只保留模型提供商、联网搜索、提示词库和全局记忆。论文工作台不再提供方案编辑器。旧地址 `/pipeline` 由前端统一回退到论文库，`/papers?tab=profiles` 显示论文库，`/settings?tab=general` 显示模型提供商。订阅与定时仍有独立的启停开关和任务编辑入口。

- 删掉了 `frontend/src/components/workspace/AgentProfilesPanel.vue`、`frontend/src/api/settings.ts`、`src/web/routes/settings.py` 和 `src/services/general_settings.py`。另从现有页面删除通用设置表单、请求、样式和入口。
- 取消 `GET/POST /api/settings` 及原通用页专用的 `GET /api/export`。不再支持通过这些接口更新通用偏好或下载整库 JSON。独立的聊天导出功能保留。
- 分析方案只保留 `GET /api/agent-profiles` 和 `GET /api/agent-profiles/{profile_id}/analysis-defaults`。删除单条详情、创建、更新、删除和复制接口及对应服务、数据库写入方法。列表只返回 ID、名称、图标、说明和复杂度。单篇、批量分析和定时快筛仍能选取内置及已保存的方案。
- 分析启动页从运行历史响应的 `default_budget` 读取实际轮次，不再请求通用设置。数据库中原有方案、来源开关、模型备用配置、通知和默认预算保持原值。已有偏好仍会影响执行。调度器启停只写入自己的状态字段。
- [路由测试](../tests/test_api.py) 核对已下线接口不可写入。[历史数据测试](../tests/test_runtime_preferences.py) 检查调度器开关、来源、预算和旧配置。[浏览器测试](../frontend/tests/settings.e2e.mjs) 遍历旧地址并确认没有旧接口请求。

## 上一轮全项目清理

上一轮按 Web、桌面、命令行和脚本入口逐项检查。确认没有运行入口、只写不读或只返回空结果的代码已删除。会在运行时按名称加载的来源、模型适配器、检索策略、MCP 工作进程和旧库读取逻辑均保留。仓库外的独立调用方不在检查范围内。

对照上一轮清单和当时的 Git HEAD，整文件删除共 **66 个**，包括 32 个前端文件、33 个后端源文件及相关配置和测试、1 个 Electron 预加载文件。另有存续文件中的字段、导出、分支和依赖被移除。删除数不包含工作区先前的其他删除。已退役模块对应的 6 个专用测试文件一并删除，仍有效的行为另有回归测试。之前的 [P0、P1 验收记录](P0_P1_VERIFICATION.md) 保留当时的测试数量。

<details>
<summary>展开整文件删除清单（66 个，路径相对于项目根目录）</summary>

| 目录 | 文件 |
| --- | --- |
| `electron/` | `preload.cjs` |
| `frontend/src/components/chat/` | `CitationTooltip.vue`、`GlobalSearch.vue`、`SessionList.vue`、`SessionTags.vue` |
| `frontend/src/components/chat/blocks/` | `BlockActions.vue`、`index.ts` |
| `frontend/src/components/chat/message/` | `MessageSearch.vue` |
| `frontend/src/components/chat/tools/` | `ToolBlockGroup.vue` |
| `frontend/src/components/knowledge/` | `KnowledgeGraph.vue` |
| `frontend/src/components/mcp/` | `McpManager.vue` |
| `frontend/src/components/papers/` | `PaperCardEnhanced.vue` |
| `frontend/src/components/pdf-chat/` | `index.ts` |
| `frontend/src/components/pdf/` | `SessionList.vue` |
| `frontend/src/components/settings/` | `SyntaxThemeSelector.vue` |
| `frontend/src/composables/` | `useMermaid.ts`、`usePdfSelection.ts`、`useSlashCommands.ts`、`useSmoothStream.ts`、`useVirtualScroll.ts` |
| `frontend/src/config/providers/` | `index.ts`、`logos.ts` |
| `frontend/src/services/knowledge/` | `index.ts` |
| `frontend/src/services/` | `mcp.ts` |
| `frontend/src/services/mcp/` | `index.ts` |
| `frontend/src/services/provider/` | `health.ts`、`index.ts` |
| `frontend/src/services/skills/` | `index.ts` |
| `frontend/src/services/tools/` | `executor.ts`、`index.ts` |
| `frontend/src/stores/` | `tools.ts` |
| `frontend/src/types/` | `tool.ts`、`websearch.ts` |
| `src/agents/` | `synthesizer.py` |
| `src/models/` | `analysis.py`、`contracts.py` |
| `src/services/` | `batch_processor.py`、`collection_pipeline.py`、`concurrency.py`、`exceptions.py`、`log_filter.py`、`observability.py`、`safe_io.py`、`tracing.py`、`xss_protection.py` |
| `src/services/llm_adapters/` | `llm_images.py`、`llm_rerank.py`、`retry_utils.py` |
| `src/utils/` | `converters.py` |
| `src/web/helpers/` | `__init__.py`、`storage.py` |
| `src/web/` | `request_models.py` |
| `src/web/routes/` | `crawl.py`、`observability.py`、`reports.py` |
| `src/workflows/` | `__init__.py`、`daily_digest.yaml`、`deep_research.yaml`、`engine.py`、`paper_analysis.yaml` |
| `tests/` | `test_contracts.py`、`test_llm_special_caps.py`、`test_safe_io_xss.py`、`test_tracing.py`、`test_workflow_engine.py`、`test_workflow_integration.py` |

</details>

## 其他保留与清理的功能

| 范围 | 清理和保留的行为 | 验证依据 |
| --- | --- | --- |
| 订阅与定时 | 移除旧采集、报告路由和重复客户端。保留订阅过滤、手动采集、Cron 和间隔触发。计划执行使用已绑定的方案，自动快筛需启用，失败来源不能记为成功 | [调度测试](../tests/test_discovery_schedule.py) 覆盖重启、开关、方案传入快筛、清空方案、空采集和失败日志 |
| 论文分析 | 删除没有生产入口的 YAML 工作流、旧阶段配置写入和旧批处理器。保留实际执行的分析方案、运行记录、事件与结果 | [方案执行测试](../tests/test_profile_execution.py) 核对模型、工具、轮次和报告。[启动测试](../tests/test_startup_preservation.py) 核对旧表不变和历史日志可读 |
| 设置、助手与提示词 | 删除无效环境配置和重复的本地状态。保留实际使用的来源偏好读取、提供商、检索配置和模型参数。“用作系统提示词”会打开绑定窗口 | [环境配置](../tests/test_environment_settings.py)、[运行时偏好](../tests/test_runtime_preferences.py)、[设置效果](../tests/test_settings_effects.py) 和 [助手请求](../tests/test_assistant_execution.py) |
| MCP | 移除只保存却不执行的 11 个全局字段，包括“最大并发调用”、连接重试、缓存和日志设置。保留默认审批和自动启动，按服务器设置的超时、启用状态及工具权限仍生效。读取失败可重试，保存失败不会提前改变权限，恢复默认会同步运行中的权限 | [管理接口测试](../tests/test_mcp_admin_api.py) 覆盖旧文件、写入失败、权限更新、自动启动和重置 |
| 对话、PDF 与知识库 | 删除重复的会话、工具面板、空的知识图谱页签和旧 PDF 占位入口。保留真实 PDF 阅读器、问答、向量检索和后端图谱检索。工具结果按调用 ID 更新 | [流式对话测试](../frontend/tests/chat-stream.test.mjs)、[本地设置测试](../frontend/tests/local-settings.test.mjs) 和 [知识库测试](../tests/test_kb_configuration.py) |
| 工具与桌面 | 删除空预加载脚本、重复工具状态和无效工具参数。纯文本代码不再预加载绘图库。Windows 超时先关闭当前作业，再按需清理进程，执行记录写完即释放连接 | [工具测试](../tests/test_tools.py) 和 [Electron 主进程](../electron/main.js) |

## 对外接口和旧数据

- 旧的 `/api/observability/` 下的 `logs`、`agents`、`workflows`、`workflow/{execution_id}`、`quality` 及 `/ws/observability` 已移除。`system` 返回服务运行时长，`dashboard` 返回该数据和时间戳。`/metrics` 返回 Prometheus 采集结果，缺少可选依赖时返回 503。见[观测测试](../tests/test_observability.py)。
- 精讲生成和上传不再返回无法查询的 `task_id`。上传按标题去重，不再返回固定为空的 `arxiv_id`。本地文本提取无需初始化模型服务。按论文查询可使用 `GET /api/lectures?paper_id=...`。`GET /api/lecture/{lecture_id}/qa/history` 需要 `session_id`，缺失返回 422，会话不存在或不属于该精讲返回 404。见[精讲测试](../tests/test_lecture_routes.py)。
- `/api/mcp/settings` 只接受 `trustMode` 和 `autoStartEnabled`，提交废弃字段返回 422。旧 JSON 文件仍能读取，保存时仅写有效字段。知识库查询工具已从参数声明中移除没有执行逻辑的 `query_type`。
- 旧 `.env` 中停用的模型、审稿、输出格式等字段会被忽略。模型供应商和定时任务用界面配置。保留的启动选项示例见 [.env.example](../.env.example)。
- 新数据库不再创建 `analysis_pipeline_config`、`analysis_stage_logs`、`pipeline_runs`、`pipeline_stage_traces`、`element_summaries`、`paper_evaluations`。已有数据库中这些表保持原样。存在兼容字段时仍能通过 `GET /api/analysis/logs/{paper_id}` 读取旧日志。没有执行清库或删除历史表的迁移。

## 验收结果

| 检查 | 结果 |
| --- | --- |
| 后端离线回归 | 925 项通过，0 项失败，1 项跳过，27 条警告，退出码 0。原管理页面及写入流程的用例已由下线、只读和历史数据兼容测试替代。跳过项是[依赖可选 Unstructured 的测试](../tests/test_document_parser.py#L308)。包含精讲 PDF 上传、同标题重复关联、写入失败和沙箱超时回归。 |
| 前端与打包 | `node --test tests/*.test.mjs` 通过 23 项，`npm.cmd run build` 类型检查和生产构建成功。Vite 生成 79 个代码块。除专用类型目录外，未出现在产物中的文件只有 [canvas-export/types.ts](../frontend/src/utils/canvas-export/types.ts)，它由多个适配器通过类型导入引用 |
| 浏览器生产包 | [浏览器验收](../tests/discovery_browser.py) 分别使用 `--dist`、`--settings --dist`、`--controls --dist`。三组退出码均为 0，覆盖订阅与定时、采集到分析、PDF 阅读、四个保留的设置入口、历史地址回退、供应商保存及回滚、Qdrant 原文检索、权限与生成参数、已有方案切换及清空、提示词绑定和记忆隔离 |
| Windows 桌面 | 在独立临时副本用真实 `start-desktop.bat`、Electron 和现有 `frontend/dist` 启动。测试钩子隐藏并在验收后关闭窗口。带入 `ELECTRON_RUN_AS_NODE=1`，仍成功加载页面、健康检查和设置。设置页和论文工作台各有四个入口，旧通用接口返回 404。通过侧栏进入 MCP，完成保存、重新打开、恢复默认，并核对实际审批权限。批处理退出码为 0 |
| 数据保留 | 从原 SQLite 数据库以只读连接制作临时副本。版本 19 连续初始化两次，完整性检查通过。21 张表的记录数、9 张配置表的全部原字段值、6 张旧表的结构与内容均保持一致。方案只读列表与数据库逐项一致，未新增待快筛项目 |
| 脚本执行 | 上一轮验证保持原 5 秒限时，连续 3 次文本脚本通过。实际绘图得到 21,872 字节的 PNG。限时 1 秒的脚本约 1.05 秒后终止，未输出延迟标记，数据库状态为超时，测试库可立即关闭和移除 |

未运行依赖公网的 `test_crawlers_live.py`，未向真实外部模型、通知渠道或 MCP 服务器发送测试任务。浏览器验收使用本地测试数据和可控的上游响应，检查页面操作、保存、重载及实际发出的请求参数。此处的桌面启动检查不涵盖安装包发布。

## 打开桌面端

退出已打开的旧实例，再双击仓库根目录的 [start-desktop.bat](../start-desktop.bat)。脚本使用 `paperagent` Conda 环境，Electron 从本地动态端口加载 `frontend/dist`。修改前端源代码后，在 `frontend` 目录执行 `npm.cmd run build` 更新现有产物。
