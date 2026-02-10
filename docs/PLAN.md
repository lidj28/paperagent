# PDF 结构化解析升级计划（修订版 v3）

## 实施进度总览

| 模块 | 状态 | 说明 |
|------|------|------|
| Phase 0: 契约与兼容层 | ✅ 完成 | method归一化、主键修复、GPU卸载、DB索引 |
| Phase 1: 后端能力 | ✅ 完成 | extract_pages + schedule_pages + 页级解析 |
| Phase 2: reparse + SSE | ✅ 完成 | SSE渐进解析 + 并发锁 + 缓存完整性判断 |
| Phase 3: 前端渐进渲染 | ✅ 完成 | SSE消费 + 进度条 + hybrid模式 + 增量渲染 |
| Phase 4: 回归与压测 | ✅ 完成 | 单元测试通过，代码验证OK |

---

## 0. 背景与目标

当前痛点：
- 轻量模式（PyMuPDF）速度快，但公式、图片、代码块识别能力不足。
- 标准/高级模式精度高，但 GPU 压力大、耗时长，用户首屏等待明显。
- 当前 reparse 为"一次性全量返回"，无法做到渐进可见。
- **GPU 内存不释放**：Pix2Text/MinerU 解析后模型常驻 VRAM，多次使用导致 OOM。
- **数据库主键冲突**：不同方法解析同一区域生成相同 id，INSERT 失败。

本次升级目标：
- 保留轻量模式的低成本和稳定性。
- 新增 `hybrid`（PyMuPDF + 公式专项模型）作为默认优先方案。
- 建立"逐页解析 + 增量保存 + SSE 推送 + 前端渐进渲染"链路。
- 解决缓存完整性、并发重入、方法名不一致、OOM 降级不稳等高风险点。
- **解决 GPU 内存泄漏和数据库主键冲突问题**。

---

## 1. 核心决策（先定规则，再写代码）

### 1.1 统一方法 ID（Canonical）

统一使用以下 `parse_method`：
- `pymupdf`
- `hybrid`
- `pix2text`
- `mineru`

兼容别名（仅用于读取旧数据）：
- `pymupdf4llm` -> `pymupdf`

> 要求：后端入库、查询、接口返回全部使用 canonical 值；前端只消费 canonical。

### 1.2 `auto` 默认策略

`method="auto"` 的解析策略改为：
- Pix2Text 可用 -> `hybrid`
- Pix2Text 不可用 -> `pymupdf`

说明：这是"首屏速度优先 + 公式精度补强"的产品策略，不再走 `mineru -> pix2text -> pymupdf`。

**缓存查询规则**：
- 用户请求 `method="auto"` 时，先解析为实际目标方法（如 `hybrid`）
- 用 **目标方法** 查缓存，不用 `"auto"` 作为 key
- 入库时 `parse_method` 存实际方法名，不存 `"auto"`

示例：
1. 用户请求 `auto`
2. 系统判断 Pix2Text 可用 → 目标方法 = `hybrid`
3. 查缓存：`WHERE session_id=? AND parse_method='hybrid'`
4. 入库：`parse_method='hybrid'`

### 1.3 缓存判定规则（避免"部分缓存误命中"）

缓存命中分三类：
- `FULL_HIT`：目标页全部已解析。
- `PARTIAL_HIT`：仅部分页已解析。
- `MISS`：无任何页缓存。

只有 `FULL_HIT` 才能直接返回 JSON。`PARTIAL_HIT` 必须继续补齐缺失页。

### 1.4 并发策略（防重入）

同一 `session_id` 在同一时刻仅允许 1 个结构化解析任务：
- 新请求到来时若存在运行任务：
  - 默认复用已有任务（返回同一流或状态）。
  - `force=true` 时可取消旧任务并重启（可选，第二阶段再上）。

实现要求：
- 会话级锁（in-memory lock + 任务表）。
- 页级写入使用事务，避免批次间互相覆盖。

### 1.5 GPU 资源策略（新增）

**目标**：避免多模型同时驻留 VRAM，解析完成后释放显存。

**原则**：
- 同一时刻只允许一个 GPU 模型活跃（Pix2Text 或 MinerU）
- 解析完成后主动释放模型（不永久缓存）
- 切换方法前先卸载当前模型

**实现**：
- 移除 `_p2t_instance` 永久缓存，改为按需加载
- 新增 `_unload_models()` 方法：
  ```python
  def _unload_models(self):
      if self._p2t_instance:
          del self._p2t_instance
          self._p2t_instance = None
      gc.collect()
      if torch.cuda.is_available():
          torch.cuda.empty_cache()
  ```
- 解析结束后调用卸载
- MinerU 解析后显式清理（gc.collect + cuda.empty_cache）

**hybrid 特殊处理**：
- 仅加载 MFD（公式检测）+ MFR（公式识别）子模块
- 不加载完整 Pix2Text（跳过 layout parser、table recognizer、OCR）
- 如果刚用过 `pix2text` 模式且模型未卸载，可复用 MFD/MFR
- 解析完成后卸载模型

**卸载时机**：
- 默认：每次解析结束后卸载（保守策略，确保显存释放）
- 可选：通过配置改为空闲 N 分钟后卸载（LRU 策略）

---

## 2. 方案总览

### 2.1 解析能力矩阵

| 模式 | 文本/标题 | 表格 | 图片 | 公式 | 代码块 | 速度 |
|---|---|---|---|---|---|---|
| `pymupdf` | 启发式 | `find_tables()` | `get_image_info()` + block | 启发式（弱） | 启发式（新增） | 最快 |
| `hybrid` | 同 `pymupdf` | 同 `pymupdf` | 同 `pymupdf` | MFD+MFR（强） | 启发式 | 快 |
| `pix2text` | ML | ML | ML | MFD+MFR | 无/弱 | 中 |
| `mineru` | 深度 pipeline | 深度 pipeline | 深度 pipeline | 深度 pipeline | 深度 pipeline | 慢 |

### 2.2 渐进解析原则

- 先解析并返回"当前页 ± window"。
- 后续按"向后优先，再向前"补齐。
- 每批次写库后立即 SSE 推送，前端立刻增量渲染。

---

## 3. 接口与数据契约

### 3.1 `parse-methods`

`GET /api/pdf-chat/parse-methods`

返回 4 种模式（包含 `hybrid`），并标注可用性：
- `id` 使用 canonical 值。
- `auto_target` 返回当前 `auto` 会落到哪个方法。

### 3.2 reparse 请求

`POST /api/pdf-chat/sessions/{session_id}/reparse`

请求体：
```json
{
  "method": "auto",
  "currentPage": 1,
  "window": 2,
  "stream": true,
  "force": false
}
```

规则：
- `stream=false`：沿用旧行为（全量完成后 JSON）。
- `stream=true`：支持 `FULL_HIT` 直接 JSON；`PARTIAL_HIT/MISS` 走 SSE。

### 3.3 SSE 事件协议

事件 `data` 统一 JSON：
- `start`
```json
{"type":"start","method":"hybrid","done":3,"total":20,"parsedPages":[1,2,3]}
```
- `pages_done`
```json
{"type":"pages_done","method":"hybrid","pages":[4,5],"elements":[...],"done":5,"total":20}
```
- `error`
```json
{"type":"error","message":"..."}
```
- `done`
```json
{"type":"done","method":"hybrid","done":20,"total":20}
```

约束：
- `elements` 必须是"本批 delta"，不得重复发送历史批次。
- `done` 表示"已解析页数"，不是批次数。

---

## 4. 后端改造计划

### 4.1 `src/services/pdf_structure.py`

#### 4.1.1 新增 `hybrid`

- 新增 `_extract_hybrid(pdf_path, session_id, target_pages=None)`。
- 流程：
  1) PyMuPDF 抽取文本/表格/图片/代码块。
  2) 仅公式区域走 MFD+MFR。
  3) `_merge_with_formulas()` 合并并去冲突。

**MFD/MFR 加载策略**：
- 单独加载 Pix2Text 的 MFD（公式检测）+ MFR（公式识别）子模块
- 不加载完整 Pix2Text（跳过 layout parser、table recognizer）
- 如果刚用过 `pix2text` 模式且模型未卸载，可复用 MFD/MFR
- 解析完成后卸载模型（除非配置为保留）

#### 4.1.2 逐页 API

新增：
```python
extract_pages(pdf_path, session_id, pages: list[int], method: str) -> StructureResult
```

实现要求：
- `pymupdf/hybrid/pix2text`：仅处理目标页。
- `mineru`：
  - 单次任务只做一次全量推理。
  - 推理结果按页切分后按调度顺序逐批输出。
  - 禁止"每批次重复调用 MinerU pipeline"。

#### 4.1.3 OOM 降级

- 仅对明确 OOM/CUDA/ORT 异常做降级。
- 记录降级日志（包含 method/session/page 批次）。
- 降级后重试 1 次，失败则上抛，不吞掉非 OOM 异常。

#### 4.1.4 PyMuPDF 增强

- 图片：`get_image_info(hashes=True)` + digest 去重，补齐 block type=1 漏检。
- 代码块：在 `_classify_text_block()` 增加等宽字体启发式。

#### 4.1.5 GPU 资源管理（新增）

- 新增 `_unload_models()` 方法
- 所有 GPU 模式（pix2text/mineru/hybrid）解析完成后调用
- 新增 `_current_gpu_method` 状态跟踪当前加载的模型
- 切换方法时先卸载旧模型

#### 4.1.6 返回值修复（新增）

- `_extract_with_pymupdf` 返回 `parse_method="pymupdf"`（不再是 `pymupdf4llm`）
- 所有方法返回 canonical method 名

### 4.2 `src/services/database.py`

#### 4.2.1 主键修复（关键）

当前 `pdf_structure_elements` 主键是 `id`，但 `id` 由 `session_id + page + bbox + content` 生成，
不同方法解析同一区域会产生相同 id，导致主键冲突。

**修复方案**：使用 `INSERT OR REPLACE` 语义，让新数据覆盖旧数据。

或者：主键改为 `(session_id, parse_method, id)`

**迁移步骤**（如果改主键）：
1. 创建新表，主键 = `(session_id, parse_method, id)`
2. 迁移旧数据（旧 parse_method 统一为 `pymupdf`）
3. 重命名表

#### 4.2.2 新增方法

- `save_structure_elements_page(session_id, page, elements, parse_method)` — 页级写入
- `get_parsed_pages(session_id, parse_method) -> list[int]` — 查询已解析页码
- `normalize_parse_method(method) -> str` — 归一化方法名（处理 alias）

#### 4.2.3 新增索引

- `(session_id, parse_method)` — 缓存命中判断
- `(session_id, parse_method, page)` — 页级查询

#### 4.2.4 兼容旧数据

- 查询时自动处理 `pymupdf4llm` -> `pymupdf` 映射
- 写入时只用 canonical 值

### 4.3 `src/web/pdf_chat_routes.py`

改造 `reparse`：
- 先规范化 `method`（处理 `auto` 与 alias）。
- 计算 `target_page_order`。
- 判断缓存完整性（`FULL_HIT/PARTIAL_HIT/MISS`）。
- 对 `PARTIAL_HIT/MISS` 返回 SSE：每批次 -> `extract_pages` -> 页级入库 -> 推送 delta。
- 会话级任务锁，避免并发重入。

---

## 5. 前端改造计划

目标文件：`frontend/src/components/pdf/PdfViewer.vue`

改造点：
- 菜单新增 `hybrid`（四模式展示）。
- `handleReparse` 支持 SSE 消费：
  - 收到 `pages_done` 立即合并 `structuredRegions`（按 `id` 去重）。
  - 维护 `parseProgress = {done, total}`。
  - `done` 事件后关闭进度条。
- 解析顺序感知：优先显示当前页及周边页标注。
- 缓存命中时无进度条闪烁。

---

## 6. 分阶段实施（强执行顺序）

### Phase 0：契约与兼容层 ✅ 已完成
- [x] 定义 canonical method 与 alias 映射 (`normalize_method()`)
- [x] **主键修复**：复合主键 `(session_id, parse_method, id)`
- [x] **GPU 卸载机制**：`_unload_models()` + `_ensure_gpu_for()`
- [x] 数据库索引：`idx_structure_elements_method`, `idx_structure_elements_method_page`
- [x] 页级 CRUD：`save_structure_elements_page()`, `get_parsed_pages()`
- [x] `parse-methods` 端点包含 `hybrid` 和 `auto_target` 字段

### Phase 1：后端能力 ✅ 已完成
- [x] `_extract_hybrid()` 实现
- [x] OOM 降级与日志
- [x] `extract_pages(pages: list[int])` 页级解析 API
- [x] `schedule_pages(current_page, window, total)` 调度函数

**Phase 1 剩余任务详细设计：**

```python
# pdf_structure.py 新增

def extract_pages(
    self,
    pdf_path: Path,
    session_id: str,
    pages: list[int],
    method: str = "auto",
) -> StructureResult:
    """解析指定页面（用于渐进式解析）
    
    Args:
        pages: 要解析的页码列表 (1-indexed)
        method: 解析方法
    
    Returns:
        仅包含指定页面元素的 StructureResult
    """
    resolved = self.resolve_method(method)
    
    if resolved == "mineru":
        # MinerU 特殊处理：单次全量推理，按页过滤返回
        return self._extract_mineru_pages(pdf_path, session_id, pages)
    elif resolved == "pix2text":
        return self._extract_pix2text_pages(pdf_path, session_id, pages)
    elif resolved == "hybrid":
        return self._extract_hybrid_pages(pdf_path, session_id, pages)
    else:
        return self._extract_pymupdf_pages(pdf_path, session_id, pages)

def _schedule_pages(
    self,
    current_page: int,
    window: int,
    total_pages: int,
) -> list[list[int]]:
    """生成页面调度顺序（当前页优先 + 向后优先）
    
    Returns:
        批次列表，每批次包含要解析的页码
        例如 current=5, window=2, total=20:
        [[3,4,5,6,7], [8,9,10,11,12], [13,14,15,16,17], [18,19,20], [1,2]]
    """
    batch_size = window * 2 + 1
    batches = []
    
    # 第一批：当前页 ± window
    first_batch = list(range(
        max(1, current_page - window),
        min(total_pages + 1, current_page + window + 1)
    ))
    batches.append(first_batch)
    
    # 后续批次：向后优先
    next_start = first_batch[-1] + 1
    while next_start <= total_pages:
        batch = list(range(next_start, min(next_start + batch_size, total_pages + 1)))
        batches.append(batch)
        next_start = batch[-1] + 1
    
    # 最后：补齐前面的页
    if first_batch[0] > 1:
        batches.append(list(range(1, first_batch[0])))
    
    return batches
```

### Phase 2：reparse + SSE ✅ 已完成

**核心改造：`pdf_chat_routes.py` 的 `reparse_pdf_structure`**

```python
# 请求模型
class ReparseRequest(BaseModel):
    method: str = "auto"
    currentPage: int = 1
    window: int = 2
    stream: bool = True
    force: bool = False

@router.post("/sessions/{session_id}/reparse")
async def reparse_pdf_structure(session_id: str, request: ReparseRequest):
    # 1. 规范化 method
    struct_service = get_pdf_structure_service()
    resolved_method = struct_service.resolve_method(request.method)
    
    # 2. 缓存完整性判断
    db = get_database()
    cached_pages = set(db.get_parsed_pages(session_id, parse_method=resolved_method))
    total_pages = session.page_count
    all_pages = set(range(1, total_pages + 1))
    
    if cached_pages == all_pages:
        cache_status = "FULL_HIT"
    elif cached_pages:
        cache_status = "PARTIAL_HIT"
    else:
        cache_status = "MISS"
    
    # 3. FULL_HIT 直接返回 JSON
    if cache_status == "FULL_HIT" and not request.force:
        elements = db.get_structure_elements(session_id, parse_method=resolved_method)
        return {"success": True, "method": resolved_method, "cached": True, ...}
    
    # 4. PARTIAL_HIT / MISS 走 SSE
    if not request.stream:
        # 旧行为：全量解析后返回
        ...
    
    # SSE 流式返回
    return StreamingResponse(
        _stream_reparse(session_id, resolved_method, request, cached_pages, total_pages),
        media_type="text/event-stream"
    )

async def _stream_reparse(session_id, method, request, cached_pages, total_pages):
    """SSE 渐进解析生成器"""
    struct_service = get_pdf_structure_service()
    db = get_database()
    
    # 生成页面调度
    batches = struct_service._schedule_pages(request.currentPage, request.window, total_pages)
    done_count = len(cached_pages)
    
    # 发送 start 事件
    yield f"data: {json.dumps({'type': 'start', 'method': method, 'done': done_count, 'total': total_pages})}\n\n"
    
    for batch in batches:
        # 跳过已缓存的页
        pages_to_parse = [p for p in batch if p not in cached_pages]
        if not pages_to_parse:
            continue
        
        # 解析本批次
        result = struct_service.extract_pages(pdf_path, session_id, pages_to_parse, method)
        
        # 保存到数据库
        for page in pages_to_parse:
            page_elements = [e for e in result.elements if e.page == page]
            db.save_structure_elements_page(session_id, page, [e.model_dump() for e in page_elements], method)
        
        # 更新进度
        done_count += len(pages_to_parse)
        cached_pages.update(pages_to_parse)
        
        # 发送 pages_done 事件
        yield f"data: {json.dumps({
            'type': 'pages_done',
            'method': method,
            'pages': pages_to_parse,
            'elements': [e.model_dump() for e in result.elements],
            'done': done_count,
            'total': total_pages
        })}\n\n"
    
    # 发送 done 事件
    yield f"data: {json.dumps({'type': 'done', 'method': method, 'done': done_count, 'total': total_pages})}\n\n"
```

**并发锁实现：**

```python
# pdf_structure.py 或新建 pdf_structure_lock.py
import asyncio
from collections import defaultdict

class ReparseTaskManager:
    """会话级重解析任务管理器（防止并发重入）"""
    
    def __init__(self):
        self._locks: dict[str, asyncio.Lock] = defaultdict(asyncio.Lock)
        self._active_tasks: dict[str, asyncio.Task] = {}
    
    async def acquire(self, session_id: str) -> bool:
        """获取会话锁，返回是否成功"""
        return await self._locks[session_id].acquire()
    
    def release(self, session_id: str):
        """释放会话锁"""
        try:
            self._locks[session_id].release()
        except RuntimeError:
            pass
    
    def is_busy(self, session_id: str) -> bool:
        """检查会话是否有进行中的任务"""
        return self._locks[session_id].locked()

_reparse_manager = ReparseTaskManager()
```

### Phase 3：前端渐进渲染 ✅ 已完成

**改造文件：`frontend/src/components/pdf/PdfViewer.vue`**

```typescript
// 新增状态
const parseProgress = ref<{ done: number; total: number } | null>(null);
const isReparsing = ref(false);

// SSE 消费
async function handleReparse(method: string) {
  isReparsing.value = true;
  parseProgress.value = { done: 0, total: pageCount.value };
  
  const response = await fetch(`/api/pdf-chat/sessions/${sessionId}/reparse`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      method,
      currentPage: currentPage.value,
      window: 2,
      stream: true,
    }),
  });
  
  // 检查是否是 SSE
  if (response.headers.get('content-type')?.includes('text/event-stream')) {
    const reader = response.body?.getReader();
    const decoder = new TextDecoder();
    
    while (reader) {
      const { done, value } = await reader.read();
      if (done) break;
      
      const lines = decoder.decode(value).split('\n');
      for (const line of lines) {
        if (!line.startsWith('data: ')) continue;
        const event = JSON.parse(line.slice(6));
        
        switch (event.type) {
          case 'start':
            parseProgress.value = { done: event.done, total: event.total };
            break;
          case 'pages_done':
            // 增量合并元素（按 id 去重）
            mergeStructuredElements(event.elements);
            parseProgress.value = { done: event.done, total: event.total };
            break;
          case 'done':
            parseProgress.value = null;
            isReparsing.value = false;
            break;
        }
      }
    }
  } else {
    // JSON 响应（缓存命中）
    const data = await response.json();
    // 直接更新
  }
}

// 元素去重合并
function mergeStructuredElements(newElements: StructuredElement[]) {
  const existingIds = new Set(structuredRegions.value.map(e => e.id));
  for (const elem of newElements) {
    if (!existingIds.has(elem.id)) {
      structuredRegions.value.push(elem);
      existingIds.add(elem.id);
    }
  }
}
```

### Phase 4：回归与压测 ✅ 已完成
- 功能验证 + 关键路径测试 + 100 页文档体验回归。

---

## 7. 测试计划（必须补）

后端单测：
- `test_schedule_pages_order_and_boundary`
- `test_method_normalization_alias`
- `test_partial_cache_resume`
- `test_save_structure_elements_page_overwrite_single_page`
- `test_extract_pages_mineru_single_inference`
- `test_oom_fallback_only_for_oom_errors`
- `test_unload_gpu_models_releases_vram`（新增）
- `test_switch_method_unloads_previous_model`（新增）
- `test_save_elements_no_pk_conflict_cross_method`（新增）
- `test_normalize_method_auto_resolves_correctly`（新增）

接口测试：
- `test_reparse_full_hit_returns_json`
- `test_reparse_partial_hit_returns_sse_and_done`
- `test_reparse_concurrent_requests_single_active_job`

前端联调：
- SSE 增量渲染不重复。
- 切换模式后缓存命中即时展示。

---

## 8. 验收标准（DoD）

- `parse-methods` 返回 4 模式（`pymupdf/hybrid/pix2text/mineru`）。
- `auto` 策略符合：Pix2Text 可用时走 `hybrid`。
- `PARTIAL_HIT` 不会误判完成，能继续补齐。
- 同会话并发 reparse 不发生页级数据互相覆盖。
- 100 页 PDF：首批（当前页 ±2）在 1~2 秒内可见（不要求全量完成）。
- OOM 时可降级且服务不中断；非 OOM 错误不会被吞。
- **解析完成后 GPU 显存释放**（`nvidia-smi` 可验证）。（新增）
- **不同方法解析同一 PDF 不产生主键冲突**。（新增）

---

## 9. 风险与回滚

主要风险：
- SSE 长连接在代理层被缓冲或超时。
- MinerU 全量单次推理耗时仍长。
- 旧数据 method 值不一致导致缓存"看起来丢失"。
- **频繁卸载/加载模型增加延迟**（可通过配置调整卸载策略）。

回滚策略：
- 特性开关：`ENABLE_PROGRESSIVE_PARSE`（默认开）。
- 若出现故障，关闭开关回退到"全量 JSON 返回"路径。
- 保留旧查询兼容（alias）确保历史数据可读取。

---

## 11. 立即可执行的任务清单

按优先级排序，可直接开工：

### P0：快速修复（10分钟）

**1. 修复 `parse-methods` 端点，添加 hybrid 和 auto_target**

```python
# src/web/pdf_chat_routes.py 第 617 行附近

@router.get("/parse-methods")
async def get_available_parse_methods():
    """获取可用的解析方法"""
    from src.services.pdf_structure import get_pdf_structure_service
    struct_service = get_pdf_structure_service()
    
    pix2text_available = struct_service.is_pix2text_available()
    
    return {
        "methods": [
            {
                "id": "pymupdf",
                "name": "轻量模式",
                "description": "PyMuPDF4LLM — 快速解析，零额外依赖",
                "available": True,
            },
            {
                "id": "hybrid",  # 新增
                "name": "混合模式",
                "description": "PyMuPDF + MFD/MFR — 快速 + 精确公式识别",
                "available": pix2text_available,
            },
            {
                "id": "pix2text",
                "name": "标准模式",
                "description": "Pix2Text — 精确公式/表格/图片检测",
                "available": pix2text_available,
            },
            {
                "id": "mineru",
                "name": "高级模式",
                "description": "MinerU — 最精确的结构化提取，大模型",
                "available": struct_service.is_mineru_available(),
            },
        ],
        "auto_target": struct_service.resolve_auto_method(),  # 新增
    }
```

### P1：核心功能（1-2小时）

**2. 实现 `extract_pages()` 和 `_schedule_pages()`**

见 Phase 1 详细设计代码。

### P2：SSE 渐进解析（2-3小时）

**3. 改造 reparse 端点支持 SSE**

见 Phase 2 详细设计代码。

### P3：前端适配（1-2小时）

**4. PdfViewer.vue 接入 SSE + 进度条**

见 Phase 3 详细设计代码。

---

## 12. 本计划相对 v2 的关键修订

- **新增实施进度总览**，明确各阶段完成状态
- **新增立即可执行任务清单**，按优先级排序
- **补充 Phase 1-3 详细代码设计**，可直接复制实现
- **新增并发锁 `ReparseTaskManager`** 代码模板
- **新增前端 SSE 消费代码模板**
- 明确 canonical method，消除 `pymupdf` / `pymupdf4llm` 混用。
- 明确 `FULL_HIT/PARTIAL_HIT/MISS`，修复缓存完整性判定。
- 明确同会话单任务锁，避免并发重入覆盖。
- 明确 MinerU 只能"单次全量推理 + 按页回放"，禁止批次重复推理。
- 明确 SSE 事件协议与 delta 语义，避免前端重复渲染。
- **v2 新增 1.5 GPU 资源策略**，解决显存不释放问题。
- **v2 新增 4.2.1 主键修复**，解决跨方法 id 冲突。
- **v2 Phase 0 新增主键迁移、GPU 卸载、method 归一化**。
