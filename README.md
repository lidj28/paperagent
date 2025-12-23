# PaperAgent

多Agent协作的AI论文追踪与分析系统

## 功能特性

- 自动追踪arXiv、Semantic Scholar等主流论文源
- 多Agent协作深度分析论文
- PDF全文分析与图表解读
- 生成结构化分析报告
- 支持定时任务和多种输出格式

## 快速开始

```bash
# 安装依赖
pip install -e .

# 配置环境变量
cp .env.example .env
# 编辑 .env 填入 ANTHROPIC_API_KEY

# 运行
python -m src.main
```

## 项目结构

```
paperagent/
├── src/
│   ├── agents/          # Agent实现
│   ├── models/          # 数据模型
│   ├── services/        # 核心服务
│   └── main.py          # 入口
├── data/                # 数据目录
├── docs/                # 文档
└── tests/               # 测试
```

## License

MIT
