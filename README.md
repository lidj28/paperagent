# PaperAgent

**从论文里读到一个方法，接着找同样在用它的工作。** PaperAgent 把论文采集、筛选、PDF 阅读、笔记和推荐放在同一个本地工作台里。你可以先导入论文、阅读和记笔记，等需要选区问答或批量分析时再配置模型。

[快速开始](#快速开始) · [第一次使用](#第一次使用) · [推荐依据](#推荐依据) · [论文工作台指南](docs/PAPER_DISCOVERY.md) · [真实论文评测](docs/METHOD_FOCUS_EVAL.md)

![按表征探测筛选论文，右侧显示匹配的方法、来源和可回看的第 4 页](docs/images/method-recommendations.png)

例如，你在一篇 Transformer 论文里问「怎样探测隐藏表示中编码的句法结构？」如果库里有合适候选，推荐会优先找分析表示或注意力头的研究。打开右侧的 **查看方向依据**，可以追溯到提出问题的论文，有页码时还能回到当时读的那一页。

<details>
<summary>查看「我的研究」里自动整理出的三个方向</summary>

![从三篇已读论文、两处选区和两条笔记中整理出表征探测、低秩适配和知识蒸馏](docs/images/research-directions.png)

</details>

两张截图来自独立演示库，论文、作者和阅读记录为虚构样例。评测使用另外准备的真实论文。

## 快速开始

准备 **Python 3.11 或更高版本**、**Node.js 和 npm**，建议用 Python 3.12 和 Node.js 22 或更高版本。已有项目目录可跳过克隆。在仓库根目录执行后续命令。

```sh
git clone https://github.com/lidj28/paperagent.git
cd paperagent
```

### Windows PowerShell

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
npm.cmd ci --prefix frontend
npm.cmd run build --prefix frontend
.\.venv\Scripts\python.exe -m src.main web --host 127.0.0.1 --port 8200
```

如果已安装 `uv`，第二行也可用 `uv pip install --python .\.venv\Scripts\python.exe -r requirements.txt`。两种方式选一种即可。

<details>
<summary>macOS / Linux</summary>

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
npm ci --prefix frontend
npm run build --prefix frontend
python -m src.main web --host 127.0.0.1 --port 8200
```

</details>

保持终端运行，打开 [论文库](http://127.0.0.1:8200/papers)。以后启动只需最后一条命令，使用同一个 Python 环境。服务按上述命令只监听本机，按 `Ctrl+C` 停止。

## 第一次使用

1. **先收一批相关论文。** 在「论文分析 → 定时任务 → 订阅管理」新建订阅，选 arXiv、频率选「手动」，关键词填 `knowledge distillation`。保存后点「立即爬取」。也可以直接在 [PDF 阅读](http://127.0.0.1:8200/pdf-reader) 打开本地文件，推荐候选仍来自论文库。
2. **留下阅读线索。** 在论文库打开一篇论文，在详情页「评分与笔记」写下「学生模型怎样学习教师的软标签」，点击「保存笔记」，无需打分。也可以打开 PDF，读到第 2 页或主动标为已读。只打开首页不会标为已读。
3. **看它记住了什么。** 进入 [我的研究 → 自动方向](http://127.0.0.1:8200/papers?tab=research&view=automatic)，核对方向名称和来源。点「看相关论文」聚焦单个方向，或在 [为我推荐](http://127.0.0.1:8200/papers?tab=recommended) 勾选「仅看方向匹配」。可以忽略无关来源，也可以把长期跟踪的方向固定为课题。
4. **需要模型时再启用。** 在 [设置](http://127.0.0.1:8200/settings) 添加模型提供商，填写地址、模型名和所需密钥。选中 PDF 里的文字，把选区作为引用发送到对话。再回到「自动方向」，查看这段提问与哪篇论文关联。

| 想做什么 | 从哪里开始 | 费用或限制 |
| --- | --- | --- |
| 持续跟踪新论文 | 「定时任务」保存来源、关键词、分类和频率 | 采集需要联网，定时检查需要服务运行 |
| 确认表格、公式和上下文 | PDF 底栏「分区」，点击区域或拖选文字 | 默认轻量分区在本机运行。扫描件可选装 Pix2Text 或 MinerU |
| 批量评估 | 「分析配置」核对模型，在论文库勾选论文后点 **ANALYZE** | 分析可能调用多轮模型，建议先试一篇 |
| 回到上次的证据 | 「我的研究 → 阅读记录」续读，或从「课题记忆」定位原文 | 本地保存进度、摘录和笔记。删除课题也会删除该课题内的记录 |

## 推荐依据

**自动方向从正常阅读中提炼。** 读过的论文给出背景，选区提问和笔记补充你关心的部分。明确问到的方法优先。系统结合中英文术语、缩写、相邻词和句中的动作与对象，区分「使用注意力做翻译」与「探测注意力编码了什么」。仅被当作对照的方法通常权重更低。

- **不用重复抄。** 同一篇论文的同一段选区再存成笔记只记一次。想补充时，记下要验证的机制或适用条件更有用。两种方法都有原文支持时，推荐理由能分别标出选区和笔记提到的方法。无关长笔记仍可能影响排序。
- **先看依据再决定。** 系统从本机最多 1500 篇候选中查找相关论文。仅按研究方向匹配、没有分析报告的结果会标为「方向线索」，只表示内容相关。手动启用的课题优先，可以在推荐页切回自动方向。
- **可以暂停或纠正。** 在「我的研究 → 自动方向」忽略来源或暂停自动提炼。最多使用最近 60 个来源，选区线索来自已保存的用户提问与引用。模型生成的回答不会当作你的研究兴趣。

推荐在本机计算，无需 GPU、向量服务或额外的模型 token。选区问答和论文分析会把必要内容交给你配置的模型。请按私人资料保管 `data/`、配置文件和备份。

### 推荐效果如何验证

在 [CSFCube](https://github.com/iesl/CSFCube) 的 9 个方法检索任务上，前五推荐的 45 个位置中，用英文摘句模拟选区和笔记时，相关论文从 15 篇增至 19 篇。改用[中文追问和独立笔记](docs/method-questions.csv)时，从 15 篇增至 18 篇。在 [MIR](https://aclanthology.org/2025.acl-long.1390/) 的 457 个新增任务中，合用选区与笔记的已知引用召回率从 35.45% 变为 35.27%，只用阅读记录为 36.54%。

这些实验使用真实论文和模拟阅读行为，衡量的是不同形式的论文相关性。样本、标注和指标各有局限。参见 [对照结果与逐题数据](docs/METHOD_FOCUS_EVAL.md)，其中也比较了只用选区、只用笔记和两者合用。

## 开发与排错

<details>
<summary>网页打不开，或者只有 API 能访问</summary>

先检查 [后端健康状态](http://127.0.0.1:8200/health) 和 [API 文档](http://127.0.0.1:8200/docs)。后端启动时会检查 `frontend/dist/index.html`。若缺少它，在仓库根目录执行 `npm run build --prefix frontend` 后重启后端。Windows PowerShell 可以用 `npm.cmd`。

端口已占用时，将启动命令中的 `--port 8200` 改为一个空闲端口，例如 `--port 8201`。浏览器也要改用同一端口。

</details>

<details>
<summary>为什么推荐为空，或没有新论文</summary>

先检查论文库是否有其他相关论文。只有一篇本地 PDF 时，先采集一批候选。已读、在读、已收藏或明确拒绝的论文会被排除。没有自动方向时，可以先保存论文笔记或创建课题。取消「仅看方向匹配」可以同时查看有分析依据的其他候选。

</details>

<details>
<summary>前端热更新与命令行</summary>

开发时保持后端监听 8200，在第二个终端执行 `npm run dev --prefix frontend`，打开 [开发版论文库](http://127.0.0.1:5000/papers)。5000 是 Vite 的开发端口，默认转发到 8200。

在已激活的项目 Python 环境中可用 `python -m src.main --help` 查看命令行选项。

</details>

<details>
<summary>本地测试与升级</summary>

在已激活的项目 Python 环境中运行以下命令。最后一项是可选的浏览器集成测试，需要本机 Chrome 和已构建的前端。测试会创建临时数据库和三页样例 PDF，不调用模型。

```bash
python -m pip install -r requirements-dev.txt
python -m pytest tests/test_method_semantics.py tests/test_method_matching.py tests/test_method_retrieval.py tests/test_research_interests.py tests/test_research_memory.py tests/test_research_benchmark.py
python -m tests.research_browser
```

升级前先停止服务并备份 `data/`，包括默认的 `data/paperagent.db` 和本地文档。也可用 SQLite 备份接口保存运行中的数据库。升级依赖后重新构建前端，再启动服务。

</details>

## 进一步阅读

- [工作台、模型配置、阅读记忆与定时任务](docs/PAPER_DISCOVERY.md)
- [PDF 分区方式与选装模型](docs/PDF_REGIONS.md) · [分区评测](docs/PDF_REGION_EVALUATION.md)
- [方法检索评测与复现](docs/METHOD_FOCUS_EVAL.md) · [选区与笔记的历史对照](docs/METHOD_RETRIEVAL_EVAL.md)

项目代码采用 MIT 许可。外部论文、评测数据和模型各自遵循原作者的条款。
