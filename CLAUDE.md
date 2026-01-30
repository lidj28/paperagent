# PaperAgent 开发规范（Claude Code 协作版）

## 1. 项目定位
- 多 Agent 协作的 AI 论文追踪与分析系统
- 交付形态：Windows 客户端
- 核心价值：可复用、可解释的论文分析链路

## 2. 当前优先级
### P0 论文分析引擎（优先交付）
- 输入：PDF/URL/元数据
- 输出：ReadingNote / TechnicalAnalysis / CriticReport / FinalEvaluation（结构化）
- 关键要求：证据可追溯、评分可解释、支持图表/版面信息
- 主要目录：`src/agents/`、`src/models/`、`src/workflows/`、`tests/`

### P1 PDF 阅读与对话
- 仅在 P0 稳定后推进

### P2 爬取/调度/UI、MCP/Skills
- 作为后续里程碑

## 3. 现有技术栈与目录约定
- 后端与分析：Python 3 + FastAPI（已有）
- 桌面客户端：Tauri（Windows）
- 数据：SQLite + 文件存储（`data/`）
- 变更栈或引入新基础设施，先更新 `docs/ARCHITECTURE_DESIGN.md`

## 4. 并行开发与合并策略（必须遵守）
- `main` 是唯一长期分支，保持随时可用
- 每个任务必须在独立分支完成：`feat/<module>-<topic>`、`fix/<module>-<topic>`
- 合并前先 `rebase main`，处理冲突后再提交
- 合并时只改所属模块，跨模块修改要先声明
- 接口/契约先行：先定 `src/models/*` 或 workflow，再实现

### 4.1 并行开发流程（main 驱动）
- main 拉最新 → 拆分任务 → 约定模块边界与接口
- 每个子任务建独立分支 → 先写契约/测试草案 → 再实现
- 过程中频繁 `rebase main`，及时解决冲突
- 完成功能后自测 + 更新文档 → 合并回 main
- 合并顺序：基础契约/模型 → 核心分析 → 周边功能

## 5. 模块归属与边界
- 论文分析链路：`src/agents/`、`src/models/analysis.py`、`src/workflows/paper_analysis.yaml`
- PDF 解析与对话：`src/models/document.py`、`src/web/pdf_chat_routes.py`
- API 路由：`src/web/routes/`

## 6. Subagent 调度规范（结合 .claude/skills）
### 6.1 Skills → Subagent 映射
- reader → literature-review
- analyst → statistical-analysis + transformers
- critic → peer-review
- evaluator → scholar-evaluation
- reporter → scientific-writing
- pdf_specialist → 仅解析 PDF，不参与评分

### 6.2 默认调度顺序
- pdf_specialist（可选）→ reader → analyst → [critic] → evaluator → [reporter]
- critic 是否触发以 pipeline 规则为准

### 6.3 并行与依赖
- reader 完成前不调度其它分析子代理
- analyst 与 critic 可并行，但 evaluator 必须等待二者完成
- 同一输入不得被多个子代理同时改写

### 6.4 输出契约（所有 subagent 必须提供）
- summary: 结论摘要
- evidence: 证据引用（章节/图表/引文）
- confidence: 0-1
- open_questions: 待验证问题

## 7. 质量标准（Definition of Done）
- 功能通过本地基础验证（CLI/接口）
- 补齐对应测试或更新已有测试
- 更新相关文档（设计变更 → `docs/ARCHITECTURE_DESIGN.md`）
- 提交信息清晰（`feat:` / `fix:`）

## 8. 开发注意事项
- cherry-studio 为客户端参考实现
- 修复 bug 以“达到预期功能”为准，不只是“跑通”
- 不允许只写架空/未接入的代码
- 一次只完成一个功能，确保可验收后再推进
- 不要使用端口8000，5173，那里跑着其它程序
