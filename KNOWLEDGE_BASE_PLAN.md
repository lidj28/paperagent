# 知识库功能开发计划

> 生成日期：2026-02-12
> 参考：Cherry Studio 知识库设计 + paperagent 现有架构

## 现有代码盘点

### 已有的基础设施（可复用）
| 组件 | 位置 | 状态 | 说明 |
|------|------|------|------|
| EmbeddingService | `src/services/rag.py` | ✅ 完整 | BAAI/bge-small-zh-v1.5，支持缓存、批量嵌入 |
| VectorIndex | `src/services/rag.py` | ✅ 完整 | FAISS/numpy 双后端，add/search/get_item |
| chunk_text() | `src/services/pdf_chat.py` | ✅ 完整 | 500字符/50重叠，句子边界感知 |
| DatabaseService | `src/services/database.py` | ✅ 完整 | SQLite，成熟的迁移机制 |
| PDF 解析 | `src/services/document_parser.py` + `pdf_structure.py` | ✅ 完整 | pymupdf/pix2text/mineru 三模式 |
| LLM Rerank | `src/services/llm_adapters/llm_rerank.py` | ✅ 存在 | 可用于 rerank |
| HybridRetriever | `src/services/rag.py` | ✅ 完整 | BM25 + 语义混合检索 + MMR 重排 |

### 已有的前端骨架（需增强）
| 组件 | 位置 | 状态 | 说明 |
|------|------|------|------|
| KnowledgeView | `frontend/src/views/KnowledgeView.vue` | ⚠️ 骨架 | 有基本列表/详情布局 |
| KnowledgeList | `frontend/src/components/knowledge/KnowledgeList.vue` | ⚠️ 骨架 | 列表组件 |
| KnowledgeDetail | `frontend/src/components/knowledge/KnowledgeDetail.vue` | ⚠️ 骨架 | 详情/上传/设置 tabs |
| AddKnowledgeModal | `frontend/src/components/knowledge/AddKnowledgeModal.vue` | ⚠️ 骨架 | 创建弹窗 |
| knowledge store | `frontend/src/stores/knowledge.ts` | ⚠️ Mock | 有完整接口但用 Mock 后端 |
| knowledge types | `frontend/src/types/knowledge.ts` | ✅ 完整 | KnowledgeBase/Item/RAG 类型 |
| knowledge service | `frontend/src/services/knowledge/index.ts` | ⚠️ 骨架 | HTTP client 已定义 |
| KnowledgeButton | `frontend/src/components/chat/tools/KnowledgeButton.vue` | ⚠️ 存在 | 聊天中的知识库按钮 |

### 已有但**不适合**复用的旧知识库
- `src/services/knowledge.py` — 论文知识图谱（PaperKnowledge/ResearchTopic/AuthorProfile），基于 JSON 文件存储，**不是 RAG 向量知识库**
- `src/web/routes/knowledge.py` — 旧 routes，只暴露论文知识图谱 API

**结论：前端骨架 + 类型定义可以直接用，后端需要全新的 RAG 知识库服务。旧的 `knowledge.py` 保留不动（论文分析用），新建 `knowledge_base.py`。**

---

## 一、数据模型设计

在 `DatabaseService._init_database()` 中新增 3 张表：

### 1.1 knowledge_bases 表

```sql
CREATE TABLE IF NOT EXISTS knowledge_bases (
    id TEXT PRIMARY KEY,                     -- UUID
    name TEXT NOT NULL,                      -- 显示名称
    description TEXT DEFAULT '',             -- 描述
    embedding_model_id TEXT DEFAULT '',      -- embedding 模型 ID
    embedding_provider_id TEXT DEFAULT '',   -- embedding provider ID
    dimensions INTEGER DEFAULT 384,          -- 向量维度
    chunk_size INTEGER DEFAULT 500,          -- 分块大小（字符）
    chunk_overlap INTEGER DEFAULT 50,        -- 分块重叠
    top_k INTEGER DEFAULT 5,                 -- 检索返回数
    threshold REAL DEFAULT 0.5,              -- 相似度阈值
    rerank_strategy TEXT DEFAULT 'none',     -- none/bge-reranker/cohere
    document_count INTEGER DEFAULT 0,        -- 文档计数
    total_chunks INTEGER DEFAULT 0,          -- 总块数
    created_at TEXT NOT NULL,
    updated_at TEXT
);
```

### 1.2 knowledge_items 表

```sql
CREATE TABLE IF NOT EXISTS knowledge_items (
    id TEXT PRIMARY KEY,                     -- UUID
    base_id TEXT NOT NULL,                   -- 所属知识库
    type TEXT NOT NULL DEFAULT 'file',       -- file/url/note/directory
    content TEXT NOT NULL,                   -- 文件名/URL/笔记文本
    filename TEXT,                           -- 原始文件名
    file_path TEXT,                          -- 服务器存储路径
    file_size INTEGER DEFAULT 0,
    mime_type TEXT,
    status TEXT DEFAULT 'pending',           -- pending/processing/completed/failed
    progress REAL DEFAULT 0,                 -- 0-100
    error TEXT,
    chunk_count INTEGER DEFAULT 0,
    hash TEXT,                               -- 文件 SHA256（去重）
    metadata_json TEXT DEFAULT '{}',
    created_at TEXT NOT NULL,
    updated_at TEXT,
    FOREIGN KEY (base_id) REFERENCES knowledge_bases(id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_knowledge_items_base ON knowledge_items(base_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_knowledge_items_status ON knowledge_items(status);
CREATE INDEX IF NOT EXISTS idx_knowledge_items_hash ON knowledge_items(hash);
```

### 1.3 knowledge_chunks 表

```sql
CREATE TABLE IF NOT EXISTS knowledge_chunks (
    id TEXT PRIMARY KEY,                     -- UUID
    item_id TEXT NOT NULL,                   -- 所属条目
    base_id TEXT NOT NULL,                   -- 冗余：加速检索
    chunk_index INTEGER NOT NULL,            -- 块序号
    content TEXT NOT NULL,                   -- 文本内容
    embedding BLOB,                          -- numpy 向量，二进制存储
    page INTEGER,                            -- 来源页码（PDF）
    metadata_json TEXT DEFAULT '{}',
    created_at TEXT NOT NULL,
    FOREIGN KEY (item_id) REFERENCES knowledge_items(id) ON DELETE CASCADE,
    FOREIGN KEY (base_id) REFERENCES knowledge_bases(id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_knowledge_chunks_item ON knowledge_chunks(item_id);
CREATE INDEX IF NOT EXISTS idx_knowledge_chunks_base ON knowledge_chunks(base_id);
```

### 1.4 与现有 PDF Session 的关系

- **不建立外键关联**。知识库和 PDF Chat 是两个独立系统
- 聊天集成通过 **运行时选择** 实现：用户在聊天时勾选要关联的知识库 IDs
- 可选：在 `pdf_chat_sessions` 表加一列 `knowledge_base_ids TEXT DEFAULT '[]'` 记录关联

---

## 二、后端 API 设计

新建路由文件 `src/web/routes/knowledge_base.py`，前缀 `/api/kb`。

### 2.1 知识库 CRUD

| Method | Path | 说明 |
|--------|------|------|
| `GET` | `/api/kb/bases` | 列表（支持分页） |
| `POST` | `/api/kb/bases` | 创建知识库 |
| `GET` | `/api/kb/bases/{id}` | 获取详情（含 items 列表） |
| `PATCH` | `/api/kb/bases/{id}` | 更新设置 |
| `DELETE` | `/api/kb/bases/{id}` | 删除（级联删除 items + chunks + 向量索引） |

### 2.2 知识条目管理

| Method | Path | 说明 |
|--------|------|------|
| `POST` | `/api/kb/bases/{id}/documents` | 上传文件（multipart） |
| `POST` | `/api/kb/bases/{id}/urls` | 添加 URL |
| `POST` | `/api/kb/bases/{id}/notes` | 添加笔记 |
| `GET` | `/api/kb/bases/{id}/items` | 列出条目 |
| `GET` | `/api/kb/bases/{id}/items/{item_id}/status` | 查询处理状态 |
| `DELETE` | `/api/kb/bases/{id}/items/{item_id}` | 删除条目 |
| `POST` | `/api/kb/bases/{id}/items/{item_id}/retry` | 重试失败的条目 |

### 2.3 检索

| Method | Path | 说明 |
|--------|------|------|
| `POST` | `/api/kb/search` | 向量检索（支持多知识库） |

请求体：
```json
{
  "query": "...",
  "base_ids": ["id1", "id2"],
  "top_k": 5,
  "threshold": 0.5,
  "rerank": "none"
}
```

响应：
```json
{
  "results": [
    {
      "content": "...",
      "score": 0.87,
      "rerank_score": 0.92,
      "item_id": "...",
      "source": "filename.pdf",
      "page": 3,
      "chunk_index": 7
    }
  ],
  "total_matches": 12,
  "search_time_ms": 45
}
```

### 2.4 聊天集成

| Method | Path | 说明 |
|--------|------|------|
| `POST` | `/api/kb/embed` | 直接 embedding 接口（前端调用） |
| `WebSocket` | 现有 pdf_chat 的 ws | 在 chat 消息中带 `knowledge_base_ids` 字段 |

聊天集成不需要新 endpoint，而是修改现有的 `pdf_chat_routes.py` 中的聊天流程：
- 请求体增加 `knowledge_base_ids: list[str]`
- 当有知识库时，在 RAG 上下文中注入知识库检索结果

---

## 三、后端服务设计

### 3.1 KnowledgeBaseService (`src/services/knowledge_base.py`)

```python
class KnowledgeBaseService:
    """知识库核心服务"""
    
    def __init__(self, db: DatabaseService, embedding: EmbeddingService):
        self.db = db
        self.embedding = embedding
        self._indices: dict[str, VectorIndex] = {}  # base_id -> VectorIndex (内存)
    
    # === 知识库 CRUD ===
    async def create_base(self, name, description, **config) -> dict
    async def get_base(self, base_id) -> dict | None
    async def list_bases() -> list[dict]
    async def update_base(self, base_id, **updates) -> bool
    async def delete_base(self, base_id) -> bool
    
    # === 条目管理 ===
    async def add_document(self, base_id, file_path, filename, mime_type) -> dict
    async def add_url(self, base_id, url) -> dict
    async def add_note(self, base_id, content) -> dict
    async def remove_item(self, base_id, item_id) -> bool
    async def get_item_status(self, base_id, item_id) -> dict
    async def retry_item(self, base_id, item_id) -> bool
    
    # === 文档处理 ===
    async def process_item(self, base_id, item_id) -> None  # 后台任务
    async def _process_pdf(self, item, config) -> list[dict]  # -> chunks
    async def _process_text(self, item, config) -> list[dict]
    async def _process_url(self, item, config) -> list[dict]
    async def _chunk_and_embed(self, text, config) -> list[dict]
    
    # === 向量索引 ===
    def _get_or_load_index(self, base_id) -> VectorIndex
    def _rebuild_index(self, base_id) -> None
    
    # === 检索 ===
    async def search(self, query, base_ids, top_k, threshold, rerank) -> list[dict]
    
    # === 聊天集成 ===
    def format_context_for_chat(self, results) -> str  # 格式化为 prompt
```

### 3.2 文档处理 Pipeline

```
文件上传
  ↓
save to disk (data/knowledge/{base_id}/{item_id}/original.ext)
  ↓
判断类型
  ├─ PDF → 复用 document_parser.py (pymupdf/pix2text/mineru)
  ├─ TXT/MD → 直接读取
  ├─ URL → httpx 抓取 → readability 提取正文
  └─ Note → 直接使用 content
  ↓
分块 (chunk_text, 使用知识库的 chunk_size/chunk_overlap)
  ↓
批量 Embedding (EmbeddingService.embed_batch)
  ↓
存入 knowledge_chunks 表 (content + embedding BLOB)
  ↓
更新内存 VectorIndex
  ↓
更新 item status = 'completed', base.total_chunks += N
```

### 3.3 向量存储策略

**方案：每个知识库一个 VectorIndex 实例（内存），chunks 持久化到 SQLite。**

- 启动时/按需从 `knowledge_chunks` 表加载向量到 VectorIndex
- 优点：复用现有 VectorIndex + FAISS，检索快
- 缺点：大量知识库时内存占用高
- 优化：LRU 缓存，仅保留最近使用的 N 个索引在内存

```python
# 索引缓存，最多 20 个
from functools import lru_cache

MAX_CACHED_INDICES = 20
_index_cache: OrderedDict[str, VectorIndex] = OrderedDict()

def _get_or_load_index(self, base_id: str) -> VectorIndex:
    if base_id in _index_cache:
        _index_cache.move_to_end(base_id)
        return _index_cache[base_id]
    
    # 从 DB 加载
    index = VectorIndex(self.embedding.dimension)
    chunks = self.db.get_knowledge_chunks(base_id)
    for chunk in chunks:
        embedding = np.frombuffer(chunk['embedding'], dtype=np.float32)
        index.add(chunk['id'], embedding, chunk)
    
    _index_cache[base_id] = index
    if len(_index_cache) > MAX_CACHED_INDICES:
        _index_cache.popitem(last=False)  # 淘汰最久未用
    
    return index
```

### 3.4 分块策略

复用现有 `chunk_text()` 函数，但参数可配置：
- `chunk_size`: 默认 500，用户可调 200-2000
- `chunk_overlap`: 默认 50，用户可调 0-500
- 句子边界感知（已实现）

### 3.5 检索策略

```python
async def search(self, query, base_ids, top_k=5, threshold=0.5, rerank='none'):
    query_embedding = self.embedding.embed_text(query)
    
    all_results = []
    for base_id in base_ids:
        index = self._get_or_load_index(base_id)
        results = index.search(query_embedding, top_k=top_k * 3)  # 多取用于 rerank
        for chunk_id, score in results:
            if score >= threshold:
                chunk_data = index.get_item(chunk_id)
                all_results.append({...chunk_data, 'score': score})
    
    # 按分数排序
    all_results.sort(key=lambda x: x['score'], reverse=True)
    
    # 可选 Rerank
    if rerank != 'none' and len(all_results) > top_k:
        all_results = await self._rerank(query, all_results, rerank)
    
    return all_results[:top_k]
```

Rerank 实现：
- `bge-reranker`: 调用 `llm_rerank.py` 中已有的 reranker
- `cohere`: 调用 Cohere Rerank API
- 后续可扩展 cross-encoder

---

## 四、前端页面设计

### 4.1 现有页面增强

现有的 `KnowledgeView.vue` / `KnowledgeList.vue` / `KnowledgeDetail.vue` / `AddKnowledgeModal.vue` 已经有基本框架。需要：

1. **KnowledgeDetail.vue** — 增强文档上传和状态显示
   - 拖拽上传区域（已有 fileInput，增加 drag-drop）
   - 处理进度条（WebSocket 推送或轮询）
   - 批量上传支持
   - URL 添加表单（已有 urlInput）

2. **AddKnowledgeModal.vue** — 增加设置项
   - Embedding 模型选择（从 provider store 获取 embedding 模型列表）
   - 分块参数设置（chunk_size, chunk_overlap）
   - 高级设置折叠面板

3. **KnowledgeList.vue** — 显示每个知识库的文档数和状态

### 4.2 设置面板（在 KnowledgeDetail 的 settings tab 中）

- 分块参数：chunk_size slider (200-2000), chunk_overlap slider (0-500)
- 检索参数：top_k (1-20), threshold slider (0-1)
- Rerank 策略下拉选择
- Embedding 模型切换（需要重新 embed 所有文档的警告）

### 4.3 聊天集成 UI

在 `components/chat/tools/KnowledgeButton.vue` 中：
- 点击弹出知识库选择下拉
- 多选（checkbox）
- 选中的知识库显示在输入框上方的 tag 栏
- 发送消息时附带 `knowledge_base_ids`

在 `components/pdf-chat/chat/` 中同样集成。

### 4.4 引用标注

在聊天消息中，当使用了知识库检索结果时：
- 复用现有的 `CitationBlock.vue` 和 `CitationTooltip.vue`
- 后端返回的 blocks 中包含 citation block，格式：
  ```json
  {
    "type": "citation",
    "source": "paper.pdf",
    "page": 3,
    "content": "引用的原文片段",
    "score": 0.87
  }
  ```

---

## 五、文件组织

### 5.1 需要新建的文件

**后端：**
| 文件 | 说明 |
|------|------|
| `src/services/knowledge_base.py` | 知识库核心服务（KnowledgeBaseService） |
| `src/web/routes/knowledge_base.py` | 新 API 路由 `/api/kb/*` |
| `src/models/knowledge_base.py` | Pydantic 请求/响应模型 |

**前端：**
| 文件 | 说明 |
|------|------|
| `frontend/src/api/knowledgeBase.ts` | 后端 API client |
| `frontend/src/components/knowledge/KnowledgeSettings.vue` | 设置面板组件 |
| `frontend/src/components/knowledge/DocumentUploader.vue` | 拖拽上传组件 |
| `frontend/src/components/knowledge/ProcessingStatus.vue` | 处理状态/进度组件 |
| `frontend/src/components/chat/tools/KnowledgeSelector.vue` | 聊天中知识库选择器 |

### 5.2 需要修改的现有文件

| 文件 | 修改内容 |
|------|----------|
| `src/services/database.py` | 添加 3 张新表 + 索引 + CRUD 方法 |
| `src/web/app.py` | 注册新路由 `knowledge_base.router` |
| `src/services/pdf_chat.py` | 聊天时注入知识库上下文 |
| `src/web/pdf_chat_routes.py` | 请求体增加 `knowledge_base_ids` |
| `frontend/src/stores/knowledge.ts` | 切换到真实后端（HttpKnowledgeBackend），URL 指向 `/api/kb` |
| `frontend/src/components/knowledge/KnowledgeDetail.vue` | 增强上传/状态/设置 |
| `frontend/src/components/knowledge/AddKnowledgeModal.vue` | 增加 embedding 模型和分块参数 |
| `frontend/src/components/chat/tools/KnowledgeButton.vue` | 实现知识库选择功能 |
| `frontend/src/api/pdfChat.ts` | 发送消息时附带 knowledge_base_ids |

---

## 六、开发顺序

### Phase 1: 数据层 + 核心服务（⭐ 最高优先级）

| # | 任务 | 复杂度 | 依赖 | 预估工时 |
|---|------|--------|------|----------|
| 1.1 | 在 database.py 中添加 3 张新表 | 🟢 低 | 无 | 1h |
| 1.2 | 创建 `models/knowledge_base.py` Pydantic 模型 | 🟢 低 | 无 | 0.5h |
| 1.3 | 创建 `services/knowledge_base.py` 基础 CRUD | 🟡 中 | 1.1 | 2h |
| 1.4 | 实现文档处理 pipeline（PDF/TXT/URL/Note） | 🟡 中 | 1.3 | 3h |
| 1.5 | 实现向量索引管理（加载/缓存/检索） | 🟡 中 | 1.3 | 2h |

### Phase 2: API 层

| # | 任务 | 复杂度 | 依赖 | 预估工时 |
|---|------|--------|------|----------|
| 2.1 | 创建 `web/routes/knowledge_base.py` 全部 endpoints | 🟡 中 | 1.3 | 2h |
| 2.2 | 在 app.py 注册路由 | 🟢 低 | 2.1 | 0.1h |
| 2.3 | 实现文件上传 + 异步处理（后台任务） | 🟡 中 | 1.4, 2.1 | 2h |

### Phase 3: 前端基础功能

| # | 任务 | 复杂度 | 依赖 | 预估工时 |
|---|------|--------|------|----------|
| 3.1 | 创建 `api/knowledgeBase.ts` HTTP client | 🟢 低 | 2.1 | 1h |
| 3.2 | 修改 knowledge store 使用真实后端 | 🟡 中 | 3.1 | 1.5h |
| 3.3 | 增强 KnowledgeDetail（上传/状态/进度） | 🟡 中 | 3.2 | 3h |
| 3.4 | 增强 AddKnowledgeModal（模型/参数选择） | 🟢 低 | 3.2 | 1h |
| 3.5 | 知识库设置面板 | 🟢 低 | 3.2 | 1.5h |

### Phase 4: 聊天集成

| # | 任务 | 复杂度 | 依赖 | 预估工时 |
|---|------|--------|------|----------|
| 4.1 | 后端：pdf_chat 注入知识库上下文 | 🟡 中 | 1.5 | 2h |
| 4.2 | 后端：返回引用 citation blocks | 🟡 中 | 4.1 | 1.5h |
| 4.3 | 前端：KnowledgeButton 选择器 | 🟡 中 | 3.2 | 2h |
| 4.4 | 前端：聊天消息中渲染引用标注 | 🟢 低 | 4.2 | 1h |

### Phase 5: 高级功能（可后续迭代）

| # | 任务 | 复杂度 | 依赖 | 预估工时 |
|---|------|--------|------|----------|
| 5.1 | Rerank 集成（bge-reranker/cohere） | 🟡 中 | 1.5 | 2h |
| 5.2 | 处理状态 WebSocket 推送 | 🟡 中 | 2.3 | 2h |
| 5.3 | 目录批量导入 | 🟢 低 | 1.4 | 1h |
| 5.4 | 文件去重（SHA256 检查） | 🟢 低 | 1.4 | 0.5h |
| 5.5 | 知识库导出/导入 | 🔴 高 | 全部 | 3h |

### 总预估

| Phase | 工时 | 说明 |
|-------|------|------|
| Phase 1 | ~8.5h | 核心，必须先完成 |
| Phase 2 | ~4.1h | API 层 |
| Phase 3 | ~7h | 前端基础 |
| Phase 4 | ~6.5h | 聊天集成，核心价值 |
| Phase 5 | ~8.5h | 可选增强 |
| **合计** | **~34.6h** | |

### 依赖关系图

```
Phase 1 (数据层 + 服务)
    ↓
Phase 2 (API)
    ↓
Phase 3 (前端基础) ← 可与 Phase 4 后端并行
    ↓
Phase 4 (聊天集成)
    ↓
Phase 5 (高级功能)
```

---

## 附注

### 设计决策

1. **为什么不合并到旧 knowledge.py？** — 旧的是论文知识图谱（结构化数据），新的是 RAG 向量知识库（非结构化文档），职责完全不同。
2. **为什么 embedding 存 SQLite BLOB 而不是单独的向量数据库？** — 项目规模适中，SQLite + 内存 FAISS 够用，避免引入新依赖（如 ChromaDB/Milvus）。如果后续数据量超过 100 万 chunks，再考虑迁移。
3. **为什么每个知识库独立 VectorIndex？** — 支持不同知识库使用不同 embedding 模型，隔离清晰，删除知识库时直接丢弃索引。
4. **聊天集成用 Prompt 注入还是 Tool Calling？** — 先实现 Prompt 注入（简单可靠），后续可加 Tool Calling 模式让 LLM 自己决定何时检索。
