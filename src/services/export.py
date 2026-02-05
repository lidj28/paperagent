"""Export Service

渲染服务：对话导出为多种格式。

提供：
1. Markdown 导出
2. HTML 导出（带样式）
3. JSON 导出
4. 纯文本导出
"""
import json
import logging
from datetime import datetime
from pathlib import Path
from typing import Literal, Optional

from src.config import get_settings

logger = logging.getLogger(__name__)


# ==================== Types ====================

ExportFormat = Literal["markdown", "html", "json", "txt"]


# ==================== Service ====================

class ExportService:
    """对话导出服务"""

    def __init__(self, output_dir: Optional[Path] = None):
        settings = get_settings()
        self.output_dir = output_dir or (settings.data_dir / "exports")
        self.output_dir.mkdir(parents=True, exist_ok=True)

    def export_conversation(
        self,
        messages: list[dict],
        format: ExportFormat = "markdown",
        *,
        title: Optional[str] = None,
        include_metadata: bool = False,
        include_timestamps: bool = True,
        include_thinking: bool = False,
    ) -> dict:
        """导出对话

        Args:
            messages: 消息列表
            format: 导出格式
            title: 标题
            include_metadata: 是否包含元数据
            include_timestamps: 是否包含时间戳
            include_thinking: 是否包含思考过程

        Returns:
            {content, filename, mime_type, path}
        """
        if format == "markdown":
            result = self._export_markdown(messages, title, include_metadata, include_timestamps, include_thinking)
        elif format == "html":
            result = self._export_html(messages, title, include_metadata, include_timestamps, include_thinking)
        elif format == "json":
            result = self._export_json(messages, title, include_metadata)
        elif format == "txt":
            result = self._export_text(messages, title, include_timestamps)
        else:
            raise ValueError(f"Unsupported format: {format}")

        # 保存文件
        file_path = self.output_dir / result["filename"]
        file_path.write_text(result["content"], encoding="utf-8")
        result["path"] = str(file_path)

        logger.info("Exported conversation to %s (%d bytes)", result["filename"], len(result["content"]))
        return result

    def _export_markdown(
        self,
        messages: list[dict],
        title: Optional[str],
        include_metadata: bool,
        include_timestamps: bool,
        include_thinking: bool,
    ) -> dict:
        """导出为 Markdown"""
        lines = []

        if title:
            lines.append(f"# {title}")
            lines.append("")

        if include_metadata:
            lines.append(f"> Exported at: {datetime.utcnow().isoformat()}")
            lines.append(f"> Messages: {len(messages)}")
            lines.append("")

        for msg in messages:
            role = msg.get("role", "unknown")
            role_label = "👤 User" if role == "user" else "🤖 Assistant"

            timestamp = ""
            if include_timestamps and msg.get("created_at"):
                timestamp = f" ({msg['created_at']})"

            lines.append(f"## {role_label}{timestamp}")
            lines.append("")

            # 处理消息块
            blocks = msg.get("blocks", [])
            for block in blocks:
                block_type = block.get("type", "text")
                content = block.get("content", "")

                if block_type == "text":
                    lines.append(content)
                elif block_type == "code":
                    language = block.get("language", "")
                    lines.append(f"```{language}")
                    lines.append(content)
                    lines.append("```")
                elif block_type == "thinking":
                    if include_thinking:
                        lines.append("<details>")
                        lines.append("<summary>💭 Thinking</summary>")
                        lines.append("")
                        lines.append(content)
                        lines.append("")
                        lines.append("</details>")
                elif block_type == "tool_call":
                    tool_name = block.get("tool_name", "unknown")
                    lines.append(f"**🔧 Tool Call: {tool_name}**")
                    if content:
                        lines.append(f"```json\n{content}\n```")
                elif block_type == "tool_result":
                    lines.append("**📋 Tool Result:**")
                    lines.append(f"```\n{content}\n```")

                lines.append("")

            lines.append("---")
            lines.append("")

        return {
            "content": "\n".join(lines),
            "filename": f"chat-export-{int(datetime.utcnow().timestamp())}.md",
            "mime_type": "text/markdown",
        }

    def _export_html(
        self,
        messages: list[dict],
        title: Optional[str],
        include_metadata: bool,
        include_timestamps: bool,
        include_thinking: bool,
    ) -> dict:
        """导出为 HTML"""
        title = title or "Chat Export"

        html_messages = []
        for msg in messages:
            role = msg.get("role", "unknown")
            role_class = "user" if role == "user" else "assistant"
            role_label = "👤 User" if role == "user" else "🤖 Assistant"

            timestamp_html = ""
            if include_timestamps and msg.get("created_at"):
                timestamp_html = f'<span class="timestamp">{msg["created_at"]}</span>'

            blocks_html = []
            for block in msg.get("blocks", []):
                block_type = block.get("type", "text")
                content = self._escape_html(block.get("content", ""))

                if block_type == "text":
                    blocks_html.append(f"<p>{content}</p>")
                elif block_type == "code":
                    language = block.get("language", "")
                    blocks_html.append(f'<pre><code class="language-{language}">{content}</code></pre>')
                elif block_type == "thinking" and include_thinking:
                    blocks_html.append(f"""
                        <details class="thinking">
                            <summary>💭 Thinking</summary>
                            <p>{content}</p>
                        </details>
                    """)

            html_messages.append(f"""
                <div class="message {role_class}">
                    <div class="role">{role_label} {timestamp_html}</div>
                    <div class="content">{''.join(blocks_html)}</div>
                </div>
            """)

        metadata_html = ""
        if include_metadata:
            metadata_html = f"""
                <div class="metadata">
                    <p>Exported at: {datetime.utcnow().isoformat()}</p>
                    <p>Messages: {len(messages)}</p>
                </div>
            """

        html = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>{title}</title>
    <style>
        * {{ box-sizing: border-box; }}
        body {{
            font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, 'Helvetica Neue', Arial, sans-serif;
            max-width: 800px;
            margin: 0 auto;
            padding: 20px;
            background: #f5f5f5;
            color: #333;
        }}
        h1 {{ color: #1a1a2e; border-bottom: 2px solid #00f2ff; padding-bottom: 10px; }}
        .metadata {{ color: #666; font-size: 0.9em; margin-bottom: 20px; }}
        .message {{
            margin: 20px 0;
            padding: 15px;
            border-radius: 8px;
            box-shadow: 0 2px 4px rgba(0,0,0,0.1);
        }}
        .message.user {{ background: #e3f2fd; }}
        .message.assistant {{ background: #fff; }}
        .role {{ font-weight: bold; margin-bottom: 10px; color: #1a1a2e; }}
        .timestamp {{ font-weight: normal; color: #666; font-size: 0.85em; margin-left: 10px; }}
        .content p {{ margin: 10px 0; line-height: 1.6; }}
        pre {{
            background: #1a1a2e;
            color: #e0e0e0;
            padding: 15px;
            border-radius: 6px;
            overflow-x: auto;
            font-size: 0.9em;
        }}
        code {{ font-family: 'Fira Code', 'Consolas', monospace; }}
        details.thinking {{
            background: #fff3cd;
            padding: 10px;
            border-radius: 6px;
            margin: 10px 0;
        }}
        details.thinking summary {{ cursor: pointer; font-weight: bold; }}
        @media print {{
            body {{ background: white; }}
            .message {{ box-shadow: none; border: 1px solid #ddd; }}
        }}
    </style>
</head>
<body>
    <h1>{title}</h1>
    {metadata_html}
    {''.join(html_messages)}
</body>
</html>"""

        return {
            "content": html,
            "filename": f"chat-export-{int(datetime.utcnow().timestamp())}.html",
            "mime_type": "text/html",
        }

    def _export_json(
        self,
        messages: list[dict],
        title: Optional[str],
        include_metadata: bool,
    ) -> dict:
        """导出为 JSON"""
        data = {
            "title": title,
            "exported_at": datetime.utcnow().isoformat(),
            "message_count": len(messages),
            "messages": messages if include_metadata else [
                {
                    "id": m.get("id"),
                    "role": m.get("role"),
                    "blocks": m.get("blocks"),
                    "created_at": m.get("created_at"),
                }
                for m in messages
            ],
        }

        return {
            "content": json.dumps(data, ensure_ascii=False, indent=2),
            "filename": f"chat-export-{int(datetime.utcnow().timestamp())}.json",
            "mime_type": "application/json",
        }

    def _export_text(
        self,
        messages: list[dict],
        title: Optional[str],
        include_timestamps: bool,
    ) -> dict:
        """导出为纯文本"""
        lines = []

        if title:
            lines.append(title)
            lines.append("=" * len(title))
            lines.append("")

        for msg in messages:
            role = msg.get("role", "unknown")
            role_label = "User" if role == "user" else "Assistant"

            timestamp = ""
            if include_timestamps and msg.get("created_at"):
                timestamp = f" [{msg['created_at']}]"

            lines.append(f"[{role_label}]{timestamp}")

            for block in msg.get("blocks", []):
                block_type = block.get("type", "text")
                content = block.get("content", "")

                if block_type in ("text", "code"):
                    lines.append(content)

            lines.append("")
            lines.append("-" * 40)
            lines.append("")

        return {
            "content": "\n".join(lines),
            "filename": f"chat-export-{int(datetime.utcnow().timestamp())}.txt",
            "mime_type": "text/plain",
        }

    def _escape_html(self, text: str) -> str:
        """转义 HTML 特殊字符"""
        return (
            text
            .replace("&", "&amp;")
            .replace("<", "&lt;")
            .replace(">", "&gt;")
            .replace('"', "&quot;")
            .replace("'", "&#039;")
        )

    def list_exports(self, limit: int = 50) -> list[dict]:
        """列出导出文件"""
        files = sorted(self.output_dir.iterdir(), key=lambda f: f.stat().st_mtime, reverse=True)
        return [
            {
                "filename": f.name,
                "path": str(f),
                "size": f.stat().st_size,
                "created_at": datetime.fromtimestamp(f.stat().st_mtime).isoformat(),
            }
            for f in files[:limit]
            if f.is_file()
        ]

    def delete_export(self, filename: str) -> bool:
        """删除导出文件"""
        file_path = self.output_dir / filename
        if file_path.exists() and file_path.is_file():
            file_path.unlink()
            logger.info("Deleted export file: %s", filename)
            return True
        return False

    def cleanup_old_exports(self, max_age_days: int = 30) -> int:
        """清理旧导出文件"""
        from datetime import timedelta

        cutoff = datetime.utcnow() - timedelta(days=max_age_days)
        count = 0

        for file in self.output_dir.iterdir():
            if file.is_file():
                mtime = datetime.fromtimestamp(file.stat().st_mtime)
                if mtime < cutoff:
                    file.unlink()
                    count += 1

        logger.info("Cleaned up %d old export files", count)
        return count
