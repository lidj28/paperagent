"""LLM 审计服务 (Module B/H)

记录所有 LLM 调用，用于：
- 可观测性：token 用量、调用次数、成功率
- 安全审计：上行内容、工具调用
- 成本控制：预算跟踪

审计数据保留策略：3天
"""

import json
import logging
import sqlite3
import uuid
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Optional

from src.config import get_settings
from src.services.llm_provider import (
    CallContext,
    ModelTier,
    ProviderCapability,
)

logger = logging.getLogger(__name__)


class LLMAuditService:
    """LLM 调用审计服务"""

    # 审计保留天数
    RETENTION_DAYS = 3

    def __init__(self, db_path: Optional[Path] = None):
        self.settings = get_settings()
        self.db_path = db_path or (self.settings.data_dir / "llm_audit.db")
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_database()

    def _init_database(self):
        """初始化审计数据库表"""
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.cursor()

            # LLM 调用记录表
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS llm_calls (
                    request_id TEXT PRIMARY KEY,
                    provider TEXT NOT NULL,
                    model TEXT NOT NULL,
                    tier TEXT NOT NULL,
                    capability TEXT NOT NULL,
                    started_at TEXT NOT NULL,
                    ended_at TEXT,
                    duration_ms INTEGER,

                    -- 输入统计
                    prompt_tokens INTEGER DEFAULT 0,
                    input_element_ids TEXT,  -- JSON array
                    image_count INTEGER DEFAULT 0,

                    -- 输出统计
                    output_tokens INTEGER DEFAULT 0,
                    tool_call_count INTEGER DEFAULT 0,
                    tool_calls TEXT,  -- JSON array

                    -- 状态
                    success INTEGER DEFAULT 0,
                    error TEXT,

                    -- 关联
                    job_id TEXT,
                    step_id TEXT,
                    paper_id TEXT,
                    document_id TEXT
                )
            """)

            # 工具调用记录表
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS tool_calls (
                    id TEXT PRIMARY KEY,
                    request_id TEXT NOT NULL,
                    tool_name TEXT NOT NULL,
                    tool_input TEXT,  -- JSON
                    tool_output TEXT,
                    started_at TEXT NOT NULL,
                    duration_ms INTEGER,
                    success INTEGER DEFAULT 0,
                    error TEXT,
                    FOREIGN KEY (request_id) REFERENCES llm_calls(request_id)
                )
            """)

            # 日统计表
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS daily_stats (
                    date TEXT NOT NULL,
                    provider TEXT NOT NULL,
                    model TEXT NOT NULL,
                    total_calls INTEGER DEFAULT 0,
                    successful_calls INTEGER DEFAULT 0,
                    failed_calls INTEGER DEFAULT 0,
                    total_input_tokens INTEGER DEFAULT 0,
                    total_output_tokens INTEGER DEFAULT 0,
                    total_images INTEGER DEFAULT 0,
                    total_tool_calls INTEGER DEFAULT 0,
                    total_duration_ms INTEGER DEFAULT 0,
                    PRIMARY KEY (date, provider, model)
                )
            """)

            # 索引
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_llm_calls_started ON llm_calls(started_at)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_llm_calls_provider ON llm_calls(provider)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_llm_calls_job ON llm_calls(job_id)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_tool_calls_request ON tool_calls(request_id)")

            conn.commit()

    def generate_request_id(self) -> str:
        """生成请求ID"""
        return f"llm_{uuid.uuid4().hex[:16]}"

    def start_call(
        self,
        provider: str,
        model: str,
        tier: ModelTier,
        capability: ProviderCapability,
        job_id: Optional[str] = None,
        step_id: Optional[str] = None,
        paper_id: Optional[str] = None,
        document_id: Optional[str] = None,
    ) -> CallContext:
        """开始记录调用"""
        request_id = self.generate_request_id()
        context = CallContext(
            request_id=request_id,
            provider=provider,
            model=model,
            tier=tier,
            capability=capability,
        )

        # 写入数据库
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                cursor.execute("""
                    INSERT INTO llm_calls (
                        request_id, provider, model, tier, capability,
                        started_at, job_id, step_id, paper_id, document_id
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    request_id,
                    provider,
                    model,
                    tier.value,
                    capability.value,
                    context.started_at.isoformat(),
                    job_id,
                    step_id,
                    paper_id,
                    document_id,
                ))
                conn.commit()
        except Exception as e:
            logger.warning(f"Failed to start audit: {e}")

        return context

    def end_call(
        self,
        context: CallContext,
        success: bool = True,
        error: Optional[str] = None,
    ) -> None:
        """结束调用记录"""
        ended_at = datetime.now()
        context.duration_ms = int((ended_at - context.started_at).total_seconds() * 1000)
        context.success = success
        context.error = error

        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                cursor.execute("""
                    UPDATE llm_calls SET
                        ended_at = ?,
                        duration_ms = ?,
                        prompt_tokens = ?,
                        input_element_ids = ?,
                        image_count = ?,
                        output_tokens = ?,
                        tool_call_count = ?,
                        tool_calls = ?,
                        success = ?,
                        error = ?
                    WHERE request_id = ?
                """, (
                    ended_at.isoformat(),
                    context.duration_ms,
                    context.prompt_tokens,
                    json.dumps(context.input_elements),
                    context.image_count,
                    context.output_tokens,
                    len(context.tool_calls),
                    json.dumps(context.tool_calls, ensure_ascii=False),
                    1 if success else 0,
                    error,
                    context.request_id,
                ))

                # 更新日统计
                date = context.started_at.date().isoformat()
                cursor.execute("""
                    INSERT INTO daily_stats (
                        date, provider, model,
                        total_calls, successful_calls, failed_calls,
                        total_input_tokens, total_output_tokens,
                        total_images, total_tool_calls, total_duration_ms
                    ) VALUES (?, ?, ?, 1, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(date, provider, model) DO UPDATE SET
                        total_calls = total_calls + 1,
                        successful_calls = successful_calls + ?,
                        failed_calls = failed_calls + ?,
                        total_input_tokens = total_input_tokens + ?,
                        total_output_tokens = total_output_tokens + ?,
                        total_images = total_images + ?,
                        total_tool_calls = total_tool_calls + ?,
                        total_duration_ms = total_duration_ms + ?
                """, (
                    date,
                    context.provider,
                    context.model,
                    1 if success else 0,
                    0 if success else 1,
                    context.prompt_tokens,
                    context.output_tokens,
                    context.image_count,
                    len(context.tool_calls),
                    context.duration_ms,
                    # ON CONFLICT 参数
                    1 if success else 0,
                    0 if success else 1,
                    context.prompt_tokens,
                    context.output_tokens,
                    context.image_count,
                    len(context.tool_calls),
                    context.duration_ms,
                ))

                conn.commit()
        except Exception as e:
            logger.warning(f"Failed to end audit: {e}")

    def record_tool_call(
        self,
        request_id: str,
        tool_name: str,
        tool_input: dict,
        tool_output: Optional[str] = None,
        duration_ms: int = 0,
        success: bool = True,
        error: Optional[str] = None,
    ) -> None:
        """记录工具调用"""
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                cursor.execute("""
                    INSERT INTO tool_calls (
                        id, request_id, tool_name, tool_input, tool_output,
                        started_at, duration_ms, success, error
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    f"tc_{uuid.uuid4().hex[:12]}",
                    request_id,
                    tool_name,
                    json.dumps(tool_input, ensure_ascii=False),
                    tool_output,
                    datetime.now().isoformat(),
                    duration_ms,
                    1 if success else 0,
                    error,
                ))
                conn.commit()
        except Exception as e:
            logger.warning(f"Failed to record tool call: {e}")

    def cleanup_expired(self) -> int:
        """清理过期审计数据"""
        cutoff = (datetime.now() - timedelta(days=self.RETENTION_DAYS)).isoformat()

        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()

                # 删除过期的工具调用记录
                cursor.execute("""
                    DELETE FROM tool_calls
                    WHERE request_id IN (
                        SELECT request_id FROM llm_calls WHERE started_at < ?
                    )
                """, (cutoff,))

                # 删除过期的 LLM 调用记录
                cursor.execute(
                    "DELETE FROM llm_calls WHERE started_at < ?",
                    (cutoff,)
                )
                deleted = cursor.rowcount

                # 删除过期的日统计
                cutoff_date = (datetime.now() - timedelta(days=self.RETENTION_DAYS)).date().isoformat()
                cursor.execute(
                    "DELETE FROM daily_stats WHERE date < ?",
                    (cutoff_date,)
                )

                conn.commit()
                logger.info(f"Cleaned up {deleted} expired LLM audit records")
                return deleted
        except Exception as e:
            logger.error(f"Failed to cleanup expired audits: {e}")
            return 0

    def get_stats(self, days: int = 1) -> dict[str, Any]:
        """获取统计信息"""
        cutoff = (datetime.now() - timedelta(days=days)).date().isoformat()

        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()

            # 聚合统计
            cursor.execute("""
                SELECT
                    SUM(total_calls) as total_calls,
                    SUM(successful_calls) as successful_calls,
                    SUM(failed_calls) as failed_calls,
                    SUM(total_input_tokens) as total_input_tokens,
                    SUM(total_output_tokens) as total_output_tokens,
                    SUM(total_images) as total_images,
                    SUM(total_tool_calls) as total_tool_calls,
                    SUM(total_duration_ms) as total_duration_ms
                FROM daily_stats
                WHERE date >= ?
            """, (cutoff,))
            row = cursor.fetchone()

            if row:
                total_calls = row["total_calls"] or 0
                return {
                    "period_days": days,
                    "total_calls": total_calls,
                    "successful_calls": row["successful_calls"] or 0,
                    "failed_calls": row["failed_calls"] or 0,
                    "success_rate": (row["successful_calls"] or 0) / total_calls if total_calls > 0 else 0,
                    "total_input_tokens": row["total_input_tokens"] or 0,
                    "total_output_tokens": row["total_output_tokens"] or 0,
                    "total_tokens": (row["total_input_tokens"] or 0) + (row["total_output_tokens"] or 0),
                    "total_images": row["total_images"] or 0,
                    "total_tool_calls": row["total_tool_calls"] or 0,
                    "avg_duration_ms": (row["total_duration_ms"] or 0) / total_calls if total_calls > 0 else 0,
                }

            return {
                "period_days": days,
                "total_calls": 0,
                "successful_calls": 0,
                "failed_calls": 0,
                "success_rate": 0,
                "total_input_tokens": 0,
                "total_output_tokens": 0,
                "total_tokens": 0,
                "total_images": 0,
                "total_tool_calls": 0,
                "avg_duration_ms": 0,
            }

    def get_recent_calls(self, limit: int = 20) -> list[dict]:
        """获取最近的调用记录"""
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            cursor.execute("""
                SELECT * FROM llm_calls
                ORDER BY started_at DESC
                LIMIT ?
            """, (limit,))

            calls = []
            for row in cursor.fetchall():
                d = dict(row)
                if d.get("input_element_ids"):
                    d["input_element_ids"] = json.loads(d["input_element_ids"])
                if d.get("tool_calls"):
                    d["tool_calls"] = json.loads(d["tool_calls"])
                d["success"] = bool(d.get("success"))
                calls.append(d)

            return calls

    def export_diagnostic_bundle(self, output_path: Path) -> dict[str, Any]:
        """导出诊断包（脱敏）"""
        stats = self.get_stats(days=self.RETENTION_DAYS)
        recent_calls = self.get_recent_calls(limit=50)

        # 脱敏处理
        sanitized_calls = []
        for call in recent_calls:
            sanitized_calls.append({
                "request_id": call["request_id"],
                "provider": call["provider"],
                "model": call["model"],
                "tier": call["tier"],
                "capability": call["capability"],
                "started_at": call["started_at"],
                "duration_ms": call["duration_ms"],
                "prompt_tokens": call["prompt_tokens"],
                "output_tokens": call["output_tokens"],
                "image_count": call["image_count"],
                "tool_call_count": call.get("tool_call_count", 0),
                "success": call["success"],
                "error": call.get("error"),
                # 不包含实际内容，只包含 element_id 数量
                "input_element_count": len(call.get("input_element_ids", [])),
            })

        bundle = {
            "generated_at": datetime.now().isoformat(),
            "retention_days": self.RETENTION_DAYS,
            "stats": stats,
            "recent_calls": sanitized_calls,
        }

        output_path.write_text(json.dumps(bundle, indent=2, ensure_ascii=False))
        return bundle


# =============================================================================
# 全局实例
# =============================================================================

_audit_service: Optional[LLMAuditService] = None


def get_llm_audit_service() -> LLMAuditService:
    """获取审计服务单例"""
    global _audit_service
    if _audit_service is None:
        _audit_service = LLMAuditService()
    return _audit_service


__all__ = [
    "LLMAuditService",
    "get_llm_audit_service",
]
