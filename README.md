# PaperAgent

多Agent协作的AI论文追踪与分析系统

## 功能特性

- 自动追踪 arXiv、Semantic Scholar、HuggingFace 等主流论文源
- 15+ Agent 协作深度分析论文（Reader、Analyst、Critic、Evaluator...）
- PDF 全文分析与图表解读
- 生成结构化分析报告（日报、周报、专题）
- 定时任务自动爬取和报告生成
- Windows 桌面通知
- 现代化 Web 界面

## 快速开始

### 安装

```bash
# 克隆项目
git clone https://github.com/your-repo/paperagent.git
cd paperagent

# 安装依赖
pip install -r requirements.txt

# 或开发模式安装
pip install -e .
```

### 配置

```bash
# 复制环境变量模板
cp .env.example .env

# 编辑 .env 填入你的 API Key
ANTHROPIC_API_KEY=your_api_key_here
```

## 使用方法

### CLI 命令

```bash
# 查看所有命令
python -m src.main --help

# 爬取论文
python -m src.main fetch                        # 从 arXiv 爬取
python -m src.main fetch --source all           # 从所有源爬取
python -m src.main fetch --max-results 20       # 指定数量

# 分析论文
python -m src.main analyze arxiv:2401.12345     # 分析指定论文
python -m src.main analyze arxiv:2401.12345 --depth deep  # 深度分析

# 查看系统状态
python -m src.main status                       # 查看Agent状态

# 运行演示
python -m src.main demo                         # 快速演示

# 生成报告
python -m src.main report                       # 生成日报
python -m src.main report --report-type weekly  # 生成周报
python -m src.main daily                        # 每日摘要工作流
```

### Web 界面

```bash
# 启动 Web 服务
python -m src.main web

# 指定端口
python -m src.main web --port 8080

# 访问 http://127.0.0.1:8000
```

Web 界面功能：
- **仪表盘** - 系统概览、最新论文、热门主题
- **论文库** - 浏览、筛选、搜索论文
- **报告** - 查看和生成分析报告
- **Agent状态** - 监控各Agent运行状态
- **设置** - 配置数据源、定时任务、通知

### 定时任务

```bash
# 查看调度器状态
python -m src.main scheduler status

# 列出所有定时任务
python -m src.main scheduler list

# 启动调度器
python -m src.main scheduler start

# 停止调度器
python -m src.main scheduler stop

# 手动执行任务
python -m src.main run-task daily_crawl         # 执行爬取任务
python -m src.main run-task daily_digest        # 执行日报任务
```

预设任务：
| 任务ID | 名称 | 计划 | 描述 |
|--------|------|------|------|
| daily_crawl | 每日论文爬取 | 每天 7:00 | 从所有源爬取最新论文 |
| daily_digest | 每日摘要生成 | 每天 8:00 | 生成每日论文摘要 |
| weekly_report | 周报生成 | 每周一 9:00 | 生成本周论文周报 |
| cleanup | 日志清理 | 每周日 3:00 | 清理30天前的日志 |

### Windows 通知

```bash
# 发送测试通知
python -m src.main notify "测试消息"
python -m src.main notify "自定义消息" --title "自定义标题"
```

## 项目结构

```
paperagent/
├── src/
│   ├── agents/              # Agent实现
│   │   ├── base.py          # Agent基类
│   │   ├── coordinator.py   # 协调者
│   │   ├── director.py      # 总监
│   │   ├── crawlers/        # 爬虫Agents
│   │   ├── reader.py        # 阅读专家
│   │   ├── analyst.py       # 技术分析师
│   │   ├── critic.py        # 评论家
│   │   ├── evaluator.py     # 评估师
│   │   ├── synthesizer.py   # 综合分析师
│   │   ├── editor.py        # 编辑
│   │   ├── reporter.py      # 报告生成
│   │   ├── publisher.py     # 发布
│   │   └── collaboration.py # 协作模式
│   ├── models/              # 数据模型
│   ├── services/            # 核心服务
│   │   ├── llm.py           # Claude API
│   │   ├── knowledge.py     # 知识库
│   │   ├── memory.py        # 记忆机制
│   │   ├── scheduler.py     # 定时任务
│   │   └── notification.py  # 桌面通知
│   ├── web/                 # Web界面
│   │   ├── app.py           # FastAPI应用
│   │   └── templates/       # 页面模板
│   └── main.py              # CLI入口
├── data/                    # 数据目录
├── tests/                   # 测试
├── requirements.txt         # 依赖
└── pyproject.toml           # 项目配置
```

## API 端点

启动 Web 服务后可用的 API：

```
GET  /api/stats                          # 统计数据
GET  /api/papers                         # 论文列表
POST /api/crawl                          # 触发爬取
POST /api/analyze/{paper_id}             # 分析论文
POST /api/report/generate                # 生成报告
GET  /api/scheduler/status               # 调度器状态
GET  /api/scheduler/tasks                # 任务列表
POST /api/scheduler/tasks/{id}/run       # 执行任务
POST /api/scheduler/tasks/{id}/enable    # 启用任务
POST /api/scheduler/tasks/{id}/disable   # 禁用任务
GET  /api/scheduler/logs                 # 执行日志
```

## Agent 架构

```
┌─────────────────────────────────────────────────────────┐
│                    Director (总监)                       │
│                         ↓                               │
│                  Coordinator (协调者)                    │
├─────────────────────────────────────────────────────────┤
│  采集层: Scout → Collector → Archivist                  │
├─────────────────────────────────────────────────────────┤
│  分析层: Reader → Analyst → Critic                      │
├─────────────────────────────────────────────────────────┤
│  洞察层: Evaluator → Synthesizer                        │
├─────────────────────────────────────────────────────────┤
│  输出层: Reporter → Editor → Publisher                  │
└─────────────────────────────────────────────────────────┘
```

## 协作模式

- **Discussion** - 多Agent讨论达成共识
- **Review** - 同行评审机制
- **Voting** - 加权投票决策

## 环境要求

- Python >= 3.11
- Windows 10/11 (桌面通知功能)
- Anthropic API Key

## License

MIT
