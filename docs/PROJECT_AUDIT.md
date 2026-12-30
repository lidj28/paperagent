# PaperAgent 项目审计与 PDF 选区问答优化

2026-12-24 · Windows · 本地工作区

## 结论

阅读器知道用户指的是哪一段。保留选区位置附近的证据可以避免从页首截取无关内容，也省去速答时重新打开 PDF 的工作。第一轮本地样例中，同一页尾术语的解释提示从 4,262 字符降到 566 字符。

随后用 DeepSeek V4.1 Flash 和 14 篇真实论文做了 48 题同条件对照。固定每侧 360 字答全 31 题，自适应答全 45 题，固定 720 字答全 46 题。自适应平均每题 347.7 token，网关返回首段正文的中位数为 770 ms。详见[实测报告、分组与复跑方法](PDF_SELECTION_BENCHMARK.md)和[逐次用量](pdf-selection-results.csv)。证据覆盖和回答正确性单独统计。

本次对 Python 后端、脚本和测试做静态检查及离线回归，对 Vue 前端做类型检查、生产构建及阅读器浏览器回归，对 Electron 主进程和预加载脚本做语法检查。人工审查重点为 PDF 阅读、模型调用、数据库、论文采集与列表、工具审批和对应测试。范围以开始时已有大量未提交重构的工作区为准，未还原旧接口、改写 Git 历史或操作实际论文库。

## PDF 的处理规则

| 场景 | 当前行为 | 设计取舍 |
| --- | --- | --- |
| 划词解释、翻译、总结 | PDF.js 按原生 Range 从同页每侧取最多 720 个 UTF-16 单元作为候选。按句截取。解释通常每侧 180–360 字，定义可向前补。独立长句翻译或总结只取选区，短片段每侧最多 160 字 | 无需向量模型、全文读取或第二次模型判断。短英文术语保留词卡，整句、中文和公式走普通翻译。展开引用可查每轮实际邻文 |
| 缺少位置的客户端 | 优先用 PyMuPDF 直接读目标页，必要时用 pdfplumber。仅当规范化后的原文在页内唯一命中时补上下文 | 同页重复、未命中或无法解析时只使用原文，避免拿第一处同名术语解释另一处 |
| 浮窗追问 | 从每侧约 420 字读至句界，最多 720 字。必要时补足指代、标题或相邻表格。浏览器发送最近两组完整问答，每条最多 600 字符，服务端再次限制 | 速答选区上限 12,000 字符，追问上限 2,000 字符。联网仅用于搜索动作或显式开启时。当前 Flash 的无工具速答在没有显式推理需求时关闭思考 |
| 转入对话 | 仅转入本标签完成的问答。一次请求在同一 SQLite 事务写入线程、消息和计数，首轮保留选区与位置 | 浮窗消息不进浏览器持久化或正式消息表。转入时省去相邻文本，失败整批回滚。已发送给模型的材料仍受所选服务的处理方式影响 |
| 正式对话 | 自适应单段文字引用优先用局部内容，邻文仍限每侧 360 字。可指定全文、RAG、关闭 PDF 上下文或引用前后各 N 页 | N 为 0 时只读引用页。多处引用合并重叠页段，不读取远隔页段之间的空隙。未选中时自适应仍以 30,000 字符为全文门槛 |
| 重新生成 | 只读目标回答之前的历史，恢复原问题的引用。生成成功后一起保存旧版和新版 | 失败、空回复或取消时保留旧回答。没有定位信息的检索引用返回空页码，避免显示成第一页 |
| 上传和长期阅读 | 上传仍提取文本和页数，首次 RAG 才在线程池批量计算嵌入。整篇重解析更新 Markdown 后使旧索引失效 | 首次检索承担建索引开销。索引和带页码全文两类缓存各保留最近使用的 8 份文档，实际内存占用取决于各文档的大小 |

主要入口见 [PDF.js 选区](../frontend/src/components/pdf/PdfViewer.vue)、[伴随窗口](../frontend/src/components/pdf/SelectionCompanion.vue)、[定位与提示构造](../src/services/pdf_selection.py)、[聊天服务](../src/services/pdf_chat.py) 和 [HTTP 路由](../src/web/pdf_chat_routes.py)。速答 API 使用从 1 开始的页码，阅读器和正式对话的选区使用从 0 开始的页索引。

## 第一轮固定窗口的历史对照

样例采用第 10 页末尾的 `reward model`，页首带有大量无关内容，定义为 `local definition: reward model is a scorer.`。前后均通过 FastAPI 路由与临时 SQLite 库，在模型生成入口截取提示文本。追问样例原有 10 条交替发言，每条约 1,600 字符。请求大小按精简 JSON 的 UTF-8 字节计，不含连接配置、HTTP 头或服务商封装。

| 动作 | 旧提示字符 | 新提示字符 | 字符降幅 | 旧请求字节 | 新请求字节 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 解释 | 4,262 | 566 | 86.7% | 52 | 460 |
| 翻译 | 4,613 | 677 | 85.3% | 54 | 462 |
| 总结 | 4,249 | 562 | 86.8% | 54 | 462 |
| 追问 | 13,266 | 2,969 | 77.6% | 16,452 | 3,011 |

四种动作原先均触发一次后端页文本提取，且均遗漏页尾定义。新客户端在这四个样例中均命中定义，后端页文本提取次数均为零。首轮多传约 408 字节换取准确位置，追问通过裁剪历史降低请求体积。浏览器另用真实 PDF 验证同页两处 `loss` 分别处于 `cost` 和 `regret` 语境，第二处发出新请求。五组完成的问答只发一次转入请求。

上表记录的是第一轮结果。提示和窗口此后又更新过。以下片段可检查发布版相同位置的提示长度。真实论文的测量见[第二轮对照](PDF_SELECTION_BENCHMARK.md)。

```python
from src.models.pdf_chat import SelectionWindow
from src.services.pdf_selection import quick_ask_prompts, select_context

before = "wrong header " + "noise " * 850 + "local definition: "
candidate = SelectionWindow(before=before[-720:], after=" is a scorer.")
history = [
    {"role": "assistant" if i % 2 else "user", "content": f"turn{i} " + "X" * 1600}
    for i in range(10)
]
for action in ("explain", "translate", "summarize", "ask"):
    window = select_context(action, "reward model", candidate)
    parts = quick_ask_prompts("Example", action, "reward model", 10, window, "why?", history)
    prompt = "\n\n".join(parts)
    print(action, len(prompt), "local definition" in prompt)
```

## 跨模块审计结果

| 优先级 | 已复现的问题 | 已落地的修复与验证 |
| --- | --- | --- |
| 高 | 旧对话读取最早的消息，并把本轮问题重复送入模型。重试易带入后面的发言、失败时覆盖原文 | [消息存储](../src/services/database.py) 从目标之前倒序限量查询后恢复时间顺序，区分会话和线程。覆盖跨文档、混合时间戳、断流、保存失败及重试版本测试 |
| 高 | 浏览器调试日志包含整个模型连接配置。内置工具权限判定异常时存在继续分发的路径 | [聊天面板](../frontend/src/components/pdf/ChatPanel.vue) 移除该日志。[工具管线](../src/services/mcp/pipeline.py) 在权限识别失败时停止分发。测试区分普通与联网执行审批 |
| 高 | 普通流与工具流的逻辑表达式可能把密钥值作为适配器开关写入日志 | [模型服务](../src/services/llm.py)和[聊天生成](../src/services/chat_generation.py)显式取布尔值。用合成标记验证两条正常调用日志均不包含传入密钥 |
| 中 | 连接本机明文网关时重复加载代理和证书配置，影响首字 | [兼容客户端](../src/services/llm_adapters/openai_chat.py)只对回环 HTTP 简化初始化。覆盖 IPv4、IPv6、本机 HTTPS 和远端地址测试 |
| 高 | 列表先分页再筛选，导致页为空、总数偏大。客户端只在有限的已加载结果中筛选 | [论文查询](../src/services/database.py) 在分页前按来源、分数、主题、阅读状态过滤，计数共用条件。[列表](../frontend/src/components/workspace/PapersPanel.vue) 使用服务端分页。临时库覆盖组合筛选和同名前缀主题 |
| 中 | 打开对话下载最多 50,000 字符但未使用。预览、结构、历史及线程接口反复读全文列 | 阅读器复用已有页数，移除额外的全文请求。启动接口组合测试中读取完整会话行从 6 次降为 0，显式读取全文仍可用 |
| 中 | SQLite 事务退出后连接可能仍打开。多轮转入逐次落库，出错时可能只写一半 | [连接与批量写入](../src/services/database.py) 显式关闭连接。用临时数据库触发写入错误，断言消息、线程均回滚 |
| 中 | 部分模型路由缺少 URL 解析依赖，代理路径也可能被误判。论文搜索未遵循来源与年份 | [模型地址判断](../src/services/llm_adapters/url_utils.py) 统一按主机名边界判断。[论文工具](../src/services/tools.py) 按选项使用 arXiv 和 Semantic Scholar，合并结果、去重并过滤年份 |
| 中 | 若干测试仍针对已撤下的路由、旧协调器、固定嵌入维度及旧工具调用入口 | [API 测试](../tests/test_api.py) 覆盖当前手动采集、论文检索、智能体配置和分析报告。调整兼容测试并保留失败路径断言。新旧测试总数不宜直接相减作为修复数 |

## 验证与复跑

- 首次基线为 618 通过、25 失败、1 跳过，另有 16 个临时目录权限错误。切换到独立可写目录后消除环境错误。最终离线回归为 **763 通过、1 跳过、41 条警告**。跳过项需要可选依赖 `unstructured`。明确排除 `tests/test_crawlers_live.py`。
- [PDF 回归](../tests/test_pdf_selection.py) 使用真实 FastAPI、临时 SQLite 和部分真实 PDF。自动测试使用受控事件流。[浏览器回归](../frontend/tests/pdf-selection.test.mjs) 用本机 Chrome、PDF.js 和模拟 HTTP/SSE，12 个子场景全部通过，Node 连同父用例统计为 13 通过。另跑了实际模型与浏览器的端到端测试。
- Vue 类型检查和 Vite 生产构建通过。Electron 两个入口通过 Node 语法检查。Git 的工作区和暂存区空白检查均通过。
- Ruff 的未定义名、重复定义及部分高风险逻辑规则从 9 项降至 0。按项目全量规则仍有 2,795 项，其中旧式 Optional 注解 1,331 项、超长行 727 项、导入排序 196 项、未使用导入 190 项。未做全库自动改写。

以下 PowerShell 示例假设已经安装项目开发依赖，使用项目的 Python 环境，并在独立终端从仓库根目录启动。实际验收把 pytest 依赖和前端产物放在临时目录中，未覆盖用户构建目录。

```powershell
$repo = $PWD.Path
$work = Join-Path $repo (".scratch/audit-" + [guid]::NewGuid())
New-Item -ItemType Directory -Path $work | Out-Null
$env:DATA_DIR = $work
$env:PYTHONPATH = $repo
$env:HF_HUB_OFFLINE = "1"
$env:TRANSFORMERS_OFFLINE = "1"
$env:OPENAI_API_KEY = ""
$env:ANTHROPIC_API_KEY = ""
Push-Location $work
python -m pytest -q "$repo/tests" "--ignore=$repo/tests/test_crawlers_live.py" --basetemp="$work/tmp" -p no:cacheprovider
Pop-Location
python -m ruff check src tests scripts --select F821,F811,F823,F631,F601,F706,F702
node --check electron/main.js
Push-Location frontend
$env:TEST_DIST = Join-Path $work "ui"
npm.cmd run build -- --outDir $env:TEST_DIST
node --test tests/pdf-selection.test.mjs
Pop-Location
```

## 剩余风险和建议

1. **跨语言与长尾场景待验证。** 本轮真实论文以英文文字层为主。中文论文、复杂公式和其他模型仍需独立评估。扫描页没有文本层时仍需要 OCR 或截图，跨页选区不会自动拼接两页的相邻文本。首字受网关负载影响，存在偶发慢响应。
2. **位置证据存在边界。** 同名术语的浮窗消歧依赖浏览器位置。转入后重试若没有邻文且同页重名，只保留选中原文。向量检索返回的片段是候选证据，尚未逐条核实模型是否引用了它。可选全文、引用页范围或 RAG 处理跨章节问题。
3. **旧通用设置页面和管理接口已下线。** 当前保留的运行逻辑与验证范围见[全项目清理记录](UNWIRED_CODE_AUDIT.md)。
4. **部署边界和维护成本。** [本地代码执行器](../src/services/sandbox/executor.py) 自述未提供文件系统 ACL 隔离。工具审批不能替代不可信代码所需的独立运行环境。前端仍有较大的图表依赖，构建中 flowchart-elk 分块约 1.45 MB，需按实际加载场景衡量。未验证 Electron 安装包、真实外部采集或联网搜索。
