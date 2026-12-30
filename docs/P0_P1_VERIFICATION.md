# PaperAgent P0、P1 逐项验收

2026-12-29 · Windows · 本文记录清理前的 P0、P1 修复及当时的测试数量，编号沿用原审计。当前接口、删除范围及最新结果见[全项目清理与验收](UNWIRED_CODE_AUDIT.md)。

> 历史记录中的通用设置、整库导出和分析方案编辑页及其管理接口已下线。下表仅记录下线前的行为。当前保留的运行逻辑见[旧库偏好回归测试](../tests/test_runtime_preferences.py)。

## 回归结果

| 验收范围 | 结果 |
| --- | --- |
| 最终后端离线套件 | 1,056 项通过，1 项跳过，41 条警告，退出码 0。排除依赖外网的 `test_crawlers_live.py`。唯一跳过项是[默认禁用的 Unstructured 集成测试](../tests/test_document_parser.py#L301) |
| 前端已有自动化测试 | 18 项全部通过。Vue 类型检查和 Vite 生产构建均成功 |
| 浏览器验收 | 助手工具栏、工作区完整流程、通用设置、助手编辑与知识库检索均通过。最终构建在 FastAPI 同源托管下通过 `--settings --dist` 复测 |
| 向量后端 | 当前环境与临时 FAISS 环境均通过检索测试。原生 FAISS 复测和其他专项复测与后端套件有重叠，未重复计数 |

## 用户操作和执行结果

| 项目 | 操作 | 通过依据 |
| --- | --- | --- |
| P0 · 1 助手开关 | 助手默认打开联网、知识库、MCP 和思考。在工具栏全部关闭后发送、重试、重新生成，再重新开启联网和知识库 | [浏览器抓取请求](../frontend/tests/assistant-controls.e2e.mjs)得到 `false`、`[]`、`off` 和空服务器列表。MCP 服务器尚未运行时也能关闭。真实聊天路由和适配器发出的请求不再携带被关闭的工具及思考参数 |
| P0 · 1 PDF 对话 | 选中助手后显式关闭能力，再重新生成 | [PDF 选区测试](../tests/test_pdf_selection.py)和[思考参数测试](../tests/test_pdf_chat_reasoning_params.py)验证临时覆盖生效，关闭思考会清掉重新生成时的旧值。未指定的选项仍可继承助手配置 |
| P0 · 2 启动保留数据 | 在旧阶段表加入自定义阶段，连续初始化两次 PaperService | [测试](../tests/test_startup_preservation.py)逐字段对比一致。服务构造不再同步或删除旧阶段，保留原表。不会恢复修复前可能已被删除的内容 |
| P1 · 3 采集来源 | 对六个注册适配器逐个开、关，共 12 种情况。关闭 arXiv 后请求采集 | 关闭的来源从默认列表移除，适配器收到 0 次采集调用。arXiv、Semantic Scholar、Hugging Face、DBLP、OpenReview 都能重新启用。项目明确停用 ACL Anthology，界面标明不可用，强制启用返回 422 |
| P1 · 3 自动快筛 | 修改默认自动快筛后刷新 | 手动采集弹窗按设置预选快筛，仍须确认。默认关闭，已有自动任务不变 |
| P1 · 3 分析深度 | 改为快速或深入，从单篇深读页启动，另传自定义预算 | 沿用已有 12、30、60 轮档位。浏览器显示 60 轮，后端启动参数为快速 12 轮或显式指定的 23 轮。显式请求、分析方案、通用默认值按此顺序生效 |
| P1 · 3 备用密钥 | 无活动提供商时保存密钥，检查 SDK 初始化，再指定独立提供商、清除密钥 | 备用密钥进入 Anthropic 客户端。显式提供商仍用自己的凭据。设置接口只返回配置状态。保存其他字段保留原值 |
| P1 · 3 调度 | 设置每日采集 13:27、摘要 19:42 并启用。停止、重启和关闭应用后重新初始化 | 核对 SQLite 计划、APScheduler 实际任务、打开及停止状态。自定义周计划未被覆盖。只改时间不会开启摘要。无效时间返回 422，缺少目标任务返回 409 并回滚本次写入 |
| P1 · 3 任务通知 | 依次关闭、启用、关闭三个渠道，实际执行调度任务 | 桌面、SMTP、Webhook 的模拟接收端各收到一次调用。SMTP 配置不全时拒绝启用。Webhook 返回 503 不会把已完成的任务改记为失败。日志清理任务不发送通知 |
| P1 · 4 知识库 | 创建、修改、重新打开，从本地索引切换到 Qdrant，再切回 | [知识库测试](../tests/test_kb_configuration.py)核对配置、凭据状态、检索结果与移除后的索引。两个库共享本地客户端，退出立即重开成功。远程地址更改后清除原密钥。嵌入服务地址有无 `/v1` 都能生成正确请求 |
| P1 · 4 检索方式 | 用不含原文关键词的查询检索已存数据，并模拟向量服务不可用 | 浏览器从真实嵌入式 Qdrant 找回原文。检索页分别标明 Qdrant、FAISS、NumPy 或仅关键词。向量故障仍可返回关键词结果，响应不暴露连接异常原文 |
| P1 · 5 生成参数 | 在助手编辑器保存温度 0、历史 0 轮、最大输出 768、非流式，刷新后发送和重新生成 | [完整浏览器测试](../frontend/tests/settings.e2e.mjs)核对最终模型请求。历史不含旧对话。另用[适配器测试](../tests/test_assistant_execution.py)覆盖流式和非流式、普通对话、原生工具和 XML 工具模式。Anthropic 思考预算小于输出上限，无法满足最低预算时明确报错并停止请求 |
| P1 · 6 地址与健康 | 使用动态端口，依次返回 HTTP 200 和四种状态 | 显示当前 API 服务地址，使用同源 `/api`。只有 `healthy` 显示健康，`degraded`、`unhealthy`、`unknown` 分别显示降级、异常、未知。保存接口返回 `success: false` 时保留输入并显示失败 |
| P1 · 6 导出 | 点击导出，读取浏览器下载的 JSON，并核对临时库 | 对上 32 篇论文、分析记录和证据位置。当时的接口测试另核对快筛、阅读笔记、分析报告、每日摘要和通用设置。不导出 PDF、运行配置、服务密钥或通知地址。文件包含用户笔记，需妥善保存 |

## 数据保护与适用范围

- 数据库结构升级到版本 18。测试了无版本号、15、16、17 四种旧库。另从本机版本 17 的数据库只读备份到临时目录，运行两轮升级与启动检查。11 张表行数一致，旧阶段记录逐字段一致，SQLite 完整性检查和 JSON 序列化通过。没有对原库执行迁移。
- 设置与凭据保存在本地 SQLite，凭据未加密。清除已有密钥需要显式操作。导出是用户数据快照，不能用来完整恢复数据库。
- 真实运行了 Vue 页面、FastAPI、SQLite、APScheduler、嵌入式 Qdrant、前端生产构建和浏览器文件下载。通过桌面程序使用的 FastAPI 静态托管函数加载生产包，未启动用户的真实 Electron 会话。模型和远程嵌入请求在 SDK 或传输层截获，浏览器知识库样例使用固定向量。未调用付费模型、外部 MCP 工具、远程 Qdrant，也未发送真实邮件、Webhook 或桌面通知。
- 当前 Conda 环境没有原生 FAISS，默认本地向量检索走 NumPy。另在临时目录加载 FAISS 1.16.1 验证原生路径，未改装用户环境。Qdrant 使用本机已安装的 1.16.2 客户端。

## 可复测入口

在仓库根目录、已安装测试依赖的 paperagent 环境中使用以下命令。浏览器脚本会建立临时数据库、启动回环服务和无头 Chrome，退出时释放资源。运行整套测试时使用独立工作目录和临时数据目录，避免影响现有数据。

```powershell
python -m pytest -q tests/test_startup_preservation.py tests/test_assistant_execution.py tests/test_runtime_preferences.py tests/test_kb_configuration.py tests/test_pdf_selection.py tests/test_pdf_chat_reasoning_params.py
Push-Location frontend
node --test tests/*.test.mjs
node tests/assistant-controls.e2e.mjs
npm.cmd run build
Pop-Location
python -m tests.discovery_browser --settings --dist
python -m tests.discovery_browser
```

桌面入口 [start-desktop.bat](../start-desktop.bat) 会使用已存在的前端构建。正在运行的旧进程需正常退出后重新打开，才能加载本次后端和前端变更。
