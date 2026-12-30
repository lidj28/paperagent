# 性能优化实施计划

基于 2026-08-04 四维性能审计(后端事件循环 / SQLite / 前端渲染 / LLM 管道)。
基线版本:`5791379f`。原则:一次一项,每项验收后再推进(CLAUDE.md)。

## 阶段 P0 — 高收益低风险(预计各 0.5~1 天)

### P0-1 PDF chat 上下文策略重构(token 成本最大项)
- 现状:`context_range` 默认 -1 全文模式,每条消息 pdfplumber 重新解析整个 PDF 并整段进 prompt,RAG 索引被绕过(pdf_chat.py:736-745, 1502-1554)
- 改动:
  1. 全文文本按 session 缓存:优先用 DB 已存 `full_text`,不再每条消息重新解析 PDF
  2. 默认策略改为自适应:文本 < 3 万字符 → 全文;否则 → RAG 检索(top_k chunks + 当前页上下文)
  3. `_get_or_load_index` 与全文提取统一文本入口,消除单条消息双重解析(pdf_chat.py:1658/1481)
- 验收:同一会话连续 3 条消息,后端日志无重复 PDF 解析;长文档(>100页)单条消息 prompt token 明显下降;回答质量抽查(引用页码仍准确)

### P0-2 数据库列裁剪(读放大最大项)
- 现状:会话列表捞两份全文(database.py:1856 `SELECT s.*`);论文列表/去重拖 full_text+analysis(database.py:1369, 1267, 4620)
- 改动:
  1. `get_pdf_chat_sessions` 显式列投影(7 个字段)
  2. 定义 `PAPER_LIST_COLUMNS`(不含 full_text/analysis),`get_papers` 增加 `columns` 参数,列表/trending/去重路径使用
  3. `find_paper_by_normalized_title` 候选只取 `id,title_normalized,created_at`
  4. `find_paper_by_arxiv_id` 去掉前置通配 LIKE,改精确 id 匹配(入库统一 id 规范)
- 验收:列表接口响应时间对比(curl time_total);爬取入库 20 篇耗时对比

### P0-3 批量管道并发修复
- 现状:`sleep(5 * index)` 线性递增(pipeline.py:1220);采集逐篇串行下载+评分(collection_pipeline.py:395-452)
- 改动:
  1. 删除按 index 递增 sleep,改 semaphore 内固定 1-2s 间隔
  2. `_download_pdfs` / `_score_papers` 改 `asyncio.gather` + `Semaphore(4)`
- 验收:5 篇批量分析总耗时对比;日志确认并发执行且无 API 限流报错

### P0-4 残余事件循环阻塞
- 现状:lectures 上传同步解析(lectures.py:62-102);manual_crawl SSE 内同步写库(subscriptions.py:556);推荐接口同步读 200 篇+纯 Python 余弦(subscriptions.py:293-336)
- 改动:
  1. lectures 上传:写文件/move/文本提取包 `asyncio.to_thread`
  2. `_store_papers`、`db.get_paper` 进 to_thread
  3. 推荐接口:DB 查询 to_thread + `batch_embeddings` 批量取 + numpy 矩阵乘 + 60s 结果缓存
- 验收:上传大 PDF 期间并发请求 /api/skills 不超时;推荐接口冷调用 < 500ms

## 阶段 P1 — 流式体验(前端核心,预计 1~2 天)

### P1-1 流式渲染节流与分段解析
- 现状:每 chunk 全量重跑 markdown+KaTeX+高亮(MarkdownRenderer.vue:542-563);store 每 chunk 触发全列表重算(messages.ts:359, ChatPanel.vue:780-801)
- 改动:
  1. chunk 追加节流:store 侧 buffer + 150ms flush(或 rAF 合帧)
  2. MarkdownRenderer 分段缓存:按段落分块,只重新解析最后一个"活动块",已完成块缓存 HTML
  3. 流式期间跳过 KaTeX(结束后一次性渲染,mermaid 已如此)
  4. `groupedMessages` 缓存日期字符串;scrollToBottom 加"用户未上滚才跟随"
- 验收:5000+ 字含公式回复流式输出全程无卡顿(Performance 面板 long task < 50ms);最终渲染与之前一致

### P1-2 消息列表虚拟化 + content 脱离深响应式
- 改动:接入已有 useVirtualScroll(或 vue-virtual-scroller);消息按 sessionId 建索引避免全量 filter+sort
- 验收:200 条消息会话打开 < 300ms;流式期间历史消息不参与 patch(DevTools 渲染高亮验证)

## 阶段 P2 — 内存与数据库健壮性(预计 1~2 天)

### P2-1 PDF canvas 渲染窗口回收
- 改动:视口外 ±3 页 `canvas.width=0` 释放位图并重置 rendered 标记;渲染分辨率上限封顶(scale×dpr ≤ 3);缩放只失效可见页
- 验收:100 页 PDF 全滚一遍,内存稳定在 ~10 页位图水平(任务管理器/Memory 面板);来回滚动无白页闪烁超过 200ms

### P2-2 SQLite 连接工厂与写入节流
- 改动:
  1. `Database._connect()` 统一 `busy_timeout=5000; synchronous=NORMAL; foreign_keys=ON`
  2. 流式落库从每 200 字符改为每 2 秒节流,复用连接
  3. `save_structure_elements` 改 executemany
  4. 修复 database.py:3927/3932 重复定义死代码
- 验收:流式回复期间 DB 写次数(日志计数)降一个量级;并发爬取+聊天无 database is locked

### P2-3 Graph RAG 查询修复(如启用)
- 改动:`entity_chunks(entity_id, chunk_id)` 关联表 + 索引替代 JSON 数组包含判断;建索引整文档单事务 + ON CONFLICT upsert
- 验收:开启 graph_rag 的 KB 检索延迟对比;千级实体库入库耗时对比

## 阶段 P3 — 成本与长期治理(按需推进)

- P3-1 历史消息 token 预算:附件在历史中只留文件名/摘要;history 按字符预算截断(pdf_chat.py:1707, 1319)
- P3-2 会话向量索引持久化 + embed_batch(pdf_chat.py:1634);embedding 缓存退出钩子保存/增量追加(rag.py:208)
- P3-3 memory_v2 淘汰机制落地(decay 执行路径)+ 写盘 to_thread + 节流(memory_v2.py:727)
- P3-4 Reader 三条路径截断统一为结构化预算截取(reader.py:305/758/943)
- P3-5 MCP SSE 单例轮询+扇出(mcp_routes.py:1517);前端 MCP 轮询加 visibility 门控、initialize 改增量(mcp/index.ts:340)
- P3-6 katex 动态 import(检测公式才加载);解析长任务独立线程池(与检索/LLM 隔离)
- P3-7 papers 列表过滤下推 SQL 修复分页;stats/trending 60s TTL 缓存

## 验收通用要求
- 每项完成后:后端跑通 + 前端 vue-tsc 通过 + playwright 过一遍相关页面
- 性能类改动前后都要有数字对比(curl time_total / Performance 面板 / 内存曲线)
- 每完成一个阶段 git commit 一次
