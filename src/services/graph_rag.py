"""Graph RAG 服务 — 知识图谱增强检索

阶段 A: 实体与关系抽取（LLM 驱动）
阶段 B: 存储与去重
阶段 C: 图检索增强（向量检索 + 图扩展融合）
阶段 D: 图谱数据 API
"""

import json
import logging
import uuid
from typing import Optional

logger = logging.getLogger(__name__)

# ============================================================================
# 实体抽取 Prompt
# ============================================================================

ENTITY_EXTRACTION_PROMPT = """你是一个专业的知识图谱构建助手。请从给定文本中提取实体和关系。

请严格按以下 JSON 格式输出，不要输出其他内容：

{
  "entities": [
    {"name": "实体名称", "type": "实体类型"}
  ],
  "relations": [
    {"source": "源实体名称", "relation": "关系类型", "target": "目标实体名称"}
  ]
}

实体类型包括但不限于：Person, Organization, Technology, Concept, Method, Dataset, Metric, Tool, Location, Event, Paper

关系类型包括但不限于：uses, proposes, improves, evaluates_on, part_of, related_to, authored_by, belongs_to, compared_with, based_on, achieves, outperforms

规则：
- 只提取文本中明确提到的实体和关系
- 实体名称保持原文表述（英文不翻译）
- 每段文本提取 3-15 个实体，1-10 个关系
- 如果文本太短或无实质内容，返回空数组
- 不要编造文本中没有的信息"""


# ============================================================================
# 实体抽取
# ============================================================================

async def extract_entities_from_chunk(
    chunk_text: str,
    provider_id: Optional[str] = None,
    model_id: Optional[str] = None,
) -> dict:
    """从单个 chunk 中抽取实体和关系

    Returns:
        {"entities": [{"name": str, "type": str}], "relations": [{"source": str, "relation": str, "target": str}]}
    """
    if not chunk_text or len(chunk_text.strip()) < 50:
        return {"entities": [], "relations": []}

    try:
        from src.services.llm import get_llm_service, ModelTier
        llm = get_llm_service()

        # 截断过长文本
        text = chunk_text[:3000]

        response = await llm.generate(
            prompt=f"请从以下文本中提取实体和关系：\n\n{text}",
            system_prompt=ENTITY_EXTRACTION_PROMPT,
            tier=ModelTier.HAIKU,
            max_tokens=2000,
            provider_id=provider_id,
            model_id=model_id,
        )

        # 解析 JSON 响应
        return _parse_extraction_response(response)

    except Exception as e:
        logger.warning(f"[GraphRAG] 实体抽取失败: {e}")
        return {"entities": [], "relations": []}


def _parse_extraction_response(response: str) -> dict:
    """解析 LLM 返回的实体关系 JSON"""
    try:
        # 尝试直接解析
        data = json.loads(response)
    except json.JSONDecodeError:
        # 尝试提取 JSON 块
        import re
        json_match = re.search(r'\{[\s\S]*\}', response)
        if json_match:
            try:
                data = json.loads(json_match.group())
            except json.JSONDecodeError:
                return {"entities": [], "relations": []}
        else:
            return {"entities": [], "relations": []}

    entities = data.get("entities", [])
    relations = data.get("relations", [])

    # 验证格式
    valid_entities = []
    for e in entities:
        if isinstance(e, dict) and e.get("name") and e.get("type"):
            valid_entities.append({
                "name": str(e["name"]).strip(),
                "type": str(e["type"]).strip(),
            })

    valid_relations = []
    for r in relations:
        if isinstance(r, dict) and r.get("source") and r.get("relation") and r.get("target"):
            valid_relations.append({
                "source": str(r["source"]).strip(),
                "relation": str(r["relation"]).strip(),
                "target": str(r["target"]).strip(),
            })

    return {"entities": valid_entities, "relations": valid_relations}


# ============================================================================
# 图谱构建（存储 + 去重）
# ============================================================================

async def build_graph_for_chunks(
    base_id: str,
    chunk_records: list[dict],
    provider_id: Optional[str] = None,
    model_id: Optional[str] = None,
) -> dict:
    """为一批 chunks 构建知识图谱

    Args:
        base_id: 知识库 ID
        chunk_records: [{id, content, ...}, ...]

    Returns:
        {"entities_count": int, "relations_count": int}
    """
    from src.services.database import get_database
    db = get_database()

    total_entities = 0
    total_relations = 0

    for chunk in chunk_records:
        chunk_id = chunk["id"]
        content = chunk.get("content", "")

        extraction = await extract_entities_from_chunk(content, provider_id, model_id)
        entities = extraction.get("entities", [])
        relations = extraction.get("relations", [])

        if not entities:
            continue

        # 存储实体（去重合并）
        entity_name_map = {}  # (name, type) -> entity_id
        for ent in entities:
            name = ent["name"]
            etype = ent["type"]
            entity_id = db.upsert_knowledge_entity(base_id, name, etype, chunk_id)
            entity_name_map[(name, etype)] = entity_id
            total_entities += 1

        # 存储关系
        for rel in relations:
            source_name = rel["source"]
            target_name = rel["target"]
            relation_type = rel["relation"]

            # 查找源和目标实体 ID
            source_id = None
            target_id = None
            for (n, t), eid in entity_name_map.items():
                if n == source_name:
                    source_id = eid
                if n == target_name:
                    target_id = eid

            # 如果本 chunk 没有匹配到，尝试从 DB 查找
            if not source_id:
                source_entity = db.find_knowledge_entity(base_id, source_name)
                if source_entity:
                    source_id = source_entity["id"]
            if not target_id:
                target_entity = db.find_knowledge_entity(base_id, target_name)
                if target_entity:
                    target_id = target_entity["id"]

            if source_id and target_id:
                db.add_knowledge_relation(base_id, source_id, target_id, relation_type, chunk_id)
                total_relations += 1

    logger.info(f"[GraphRAG] 图谱构建完成: base={base_id}, entities={total_entities}, relations={total_relations}")
    return {"entities_count": total_entities, "relations_count": total_relations}


# ============================================================================
# 图检索增强
# ============================================================================

def graph_enhanced_search(
    base_id: str,
    chunk_ids: list[str],
    max_expand: int = 20,
) -> list[str]:
    """图检索增强：从向量搜索命中的 chunks 扩展相关 chunks

    1. 从命中 chunks 提取关联实体
    2. 通过关系表扩展相关实体
    3. 拉取关联 chunks

    Args:
        base_id: 知识库 ID
        chunk_ids: 向量检索命中的 chunk ID 列表
        max_expand: 最大扩展 chunk 数量

    Returns:
        扩展得到的新 chunk_id 列表（不含原始 chunk_ids）
    """
    from src.services.database import get_database
    db = get_database()

    if not chunk_ids:
        return []

    # Step 1: 从命中 chunks 找关联实体
    hit_entity_ids = set()
    for chunk_id in chunk_ids:
        entities = db.get_entities_by_chunk(base_id, chunk_id)
        for ent in entities:
            hit_entity_ids.add(ent["id"])

    if not hit_entity_ids:
        return []

    # Step 2: 通过关系表扩展（1 跳）
    expanded_entity_ids = set(hit_entity_ids)
    for eid in hit_entity_ids:
        related = db.get_related_entities(base_id, eid)
        for r in related:
            expanded_entity_ids.add(r["id"])

    # Step 3: 收集扩展实体关联的 chunk_ids
    expanded_chunk_ids = set()
    original_set = set(chunk_ids)
    for eid in expanded_entity_ids:
        entity = db.get_knowledge_entity_by_id(eid)
        if entity:
            cids = json.loads(entity.get("chunk_ids", "[]"))
            for cid in cids:
                if cid not in original_set:
                    expanded_chunk_ids.add(cid)

    # 限制数量
    result = list(expanded_chunk_ids)[:max_expand]
    logger.info(f"[GraphRAG] 图扩展: hit_entities={len(hit_entity_ids)}, "
                f"expanded_entities={len(expanded_entity_ids)}, new_chunks={len(result)}")
    return result


# ============================================================================
# 图谱数据 API
# ============================================================================

def get_graph_data(base_id: str, limit: int = 500) -> dict:
    """获取知识图谱可视化数据

    Returns:
        {"nodes": [{"id", "name", "type", "chunk_count"}], "edges": [{"source", "target", "relation", "id"}]}
    """
    from src.services.database import get_database
    db = get_database()

    entities = db.list_knowledge_entities(base_id, limit=limit)
    relations = db.list_knowledge_relations(base_id, limit=limit * 2)

    # 构建有效实体 ID 集合
    entity_ids = {e["id"] for e in entities}

    nodes = []
    for e in entities:
        chunk_ids = json.loads(e.get("chunk_ids", "[]"))
        nodes.append({
            "id": e["id"],
            "name": e["name"],
            "type": e["type"],
            "chunkCount": len(chunk_ids),
            "properties": json.loads(e.get("properties", "{}")) if e.get("properties") else {},
        })

    edges = []
    for r in relations:
        if r["source_entity_id"] in entity_ids and r["target_entity_id"] in entity_ids:
            edges.append({
                "id": r["id"],
                "source": r["source_entity_id"],
                "target": r["target_entity_id"],
                "relation": r["relation_type"],
            })

    return {"nodes": nodes, "edges": edges}


def get_entity_chunks(base_id: str, entity_id: str) -> list[dict]:
    """获取实体关联的 chunks 内容"""
    from src.services.database import get_database
    db = get_database()

    entity = db.get_knowledge_entity_by_id(entity_id)
    if not entity or entity.get("base_id") != base_id:
        return []

    chunk_ids = json.loads(entity.get("chunk_ids", "[]"))
    chunks = []
    for cid in chunk_ids:
        chunk = db.get_knowledge_chunk_by_id(cid)
        if chunk:
            chunks.append({
                "chunk_id": cid,
                "content": chunk.get("content", ""),
                "item_id": chunk.get("item_id", ""),
                "page": chunk.get("page"),
            })
    return chunks
