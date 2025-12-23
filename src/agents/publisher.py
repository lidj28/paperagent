"""Publisher Agent - 多渠道发布专家"""
import json
from datetime import datetime
from typing import Any, Optional
from pathlib import Path
from enum import Enum

from pydantic import BaseModel, Field

from src.agents.base import Agent, AgentConfig, AgentRole
from src.models.message import Task
from src.config import get_settings


class PublishChannel(str, Enum):
    """发布渠道"""
    FILE = "file"           # 本地文件
    EMAIL = "email"         # 邮件
    WEBHOOK = "webhook"     # Webhook (飞书/钉钉/Slack等)
    API = "api"             # API推送


class PublishResult(BaseModel):
    """发布结果"""
    channel: PublishChannel
    success: bool
    message: str = ""
    details: dict[str, Any] = Field(default_factory=dict)
    published_at: datetime = Field(default_factory=datetime.now)


PUBLISHER_SYSTEM_PROMPT = """你是一位内容发布专家(Publisher Agent)。

## 职责
1. 将报告发布到多个渠道
2. 适配不同平台的格式要求
3. 管理发布状态和历史
4. 处理发布失败和重试

## 支持的渠道
- 本地文件 (Markdown/HTML)
- 邮件推送
- Webhook (飞书/钉钉/Slack/Discord)
- API推送

## 发布策略
- 重要报告多渠道同步
- 日报定时推送
- 失败自动重试
"""


class PublisherAgent(Agent):
    """
    Publisher Agent - 多渠道发布专家

    职责：
    - 多渠道内容发布
    - 格式适配
    - 发布状态管理
    """

    def __init__(self, config: AgentConfig | None = None):
        super().__init__(
            agent_id="publisher_main",
            role=AgentRole.PUBLISHER,
            config=config,
        )
        self.settings = get_settings()
        self._publish_history: list[PublishResult] = []

    @property
    def system_prompt(self) -> str:
        return PUBLISHER_SYSTEM_PROMPT

    async def process_task(self, task: Task) -> dict[str, Any]:
        """Process publishing task"""
        action = task.input_data.get("action", "publish")

        if action == "publish":
            return await self._publish(task)
        elif action == "publish_to_channel":
            return await self._publish_to_channel(task)
        elif action == "get_history":
            return self._get_publish_history()

        return {"error": f"Unknown action: {action}"}

    async def _publish(self, task: Task) -> dict[str, Any]:
        """Publish content to multiple channels"""
        content = task.input_data.get("content", "")
        title = task.input_data.get("title", "论文分析报告")
        channels = task.input_data.get("channels", ["file"])
        format_type = task.input_data.get("format", "markdown")

        if not content:
            return {"error": "No content to publish"}

        results = []

        for channel in channels:
            try:
                channel_enum = PublishChannel(channel)
                result = await self._publish_to_single_channel(
                    content=content,
                    title=title,
                    channel=channel_enum,
                    format_type=format_type,
                )
                results.append(result)
                self._publish_history.append(result)
            except Exception as e:
                results.append(PublishResult(
                    channel=PublishChannel(channel) if channel in [c.value for c in PublishChannel] else PublishChannel.FILE,
                    success=False,
                    message=str(e),
                ))

        success_count = sum(1 for r in results if r.success)

        return {
            "action": "publish",
            "title": title,
            "channels": channels,
            "results": [r.model_dump() for r in results],
            "success_count": success_count,
            "total_count": len(channels),
            "confidence": 0.9 if success_count == len(channels) else 0.7,
        }

    async def _publish_to_channel(self, task: Task) -> dict[str, Any]:
        """Publish to a specific channel"""
        content = task.input_data.get("content", "")
        title = task.input_data.get("title", "报告")
        channel = task.input_data.get("channel", "file")
        format_type = task.input_data.get("format", "markdown")

        if not content:
            return {"error": "No content to publish"}

        try:
            channel_enum = PublishChannel(channel)
            result = await self._publish_to_single_channel(
                content=content,
                title=title,
                channel=channel_enum,
                format_type=format_type,
            )
            self._publish_history.append(result)

            return {
                "action": "publish_to_channel",
                "channel": channel,
                "result": result.model_dump(),
                "confidence": 0.9 if result.success else 0.5,
            }
        except Exception as e:
            return {"error": str(e)}

    async def _publish_to_single_channel(
        self,
        content: str,
        title: str,
        channel: PublishChannel,
        format_type: str = "markdown",
    ) -> PublishResult:
        """Publish to a single channel"""
        if channel == PublishChannel.FILE:
            return await self._publish_to_file(content, title, format_type)
        elif channel == PublishChannel.EMAIL:
            return await self._publish_to_email(content, title)
        elif channel == PublishChannel.WEBHOOK:
            return await self._publish_to_webhook(content, title)
        elif channel == PublishChannel.API:
            return await self._publish_to_api(content, title)
        else:
            return PublishResult(
                channel=channel,
                success=False,
                message=f"Unsupported channel: {channel}",
            )

    async def _publish_to_file(
        self,
        content: str,
        title: str,
        format_type: str,
    ) -> PublishResult:
        """Publish to local file"""
        try:
            output_dir = self.settings.output.output_dir
            output_dir.mkdir(parents=True, exist_ok=True)

            # 生成文件名
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            safe_title = "".join(c for c in title if c.isalnum() or c in " _-")[:50]
            ext = "html" if format_type == "html" else "md"
            filename = f"{safe_title}_{timestamp}.{ext}"

            file_path = output_dir / filename
            file_path.write_text(content, encoding="utf-8")

            return PublishResult(
                channel=PublishChannel.FILE,
                success=True,
                message=f"Published to {file_path}",
                details={"path": str(file_path), "format": format_type},
            )
        except Exception as e:
            return PublishResult(
                channel=PublishChannel.FILE,
                success=False,
                message=f"File publish failed: {str(e)}",
            )

    async def _publish_to_email(
        self,
        content: str,
        title: str,
    ) -> PublishResult:
        """Publish via email"""
        email_config = self.settings.output.email

        if not email_config or not email_config.get("enabled"):
            return PublishResult(
                channel=PublishChannel.EMAIL,
                success=False,
                message="Email not configured",
            )

        try:
            import smtplib
            from email.mime.text import MIMEText
            from email.mime.multipart import MIMEMultipart

            smtp_server = email_config.get("smtp_server", "")
            smtp_port = email_config.get("smtp_port", 587)
            username = email_config.get("username", "")
            password = email_config.get("password", "")
            recipients = email_config.get("recipients", [])

            if not all([smtp_server, username, password, recipients]):
                return PublishResult(
                    channel=PublishChannel.EMAIL,
                    success=False,
                    message="Email configuration incomplete",
                )

            # 创建邮件
            msg = MIMEMultipart("alternative")
            msg["Subject"] = f"📚 {title}"
            msg["From"] = username
            msg["To"] = ", ".join(recipients)

            # 添加纯文本和HTML版本
            text_part = MIMEText(content, "plain", "utf-8")
            html_content = self._markdown_to_simple_html(content)
            html_part = MIMEText(html_content, "html", "utf-8")

            msg.attach(text_part)
            msg.attach(html_part)

            # 发送
            with smtplib.SMTP(smtp_server, smtp_port) as server:
                server.starttls()
                server.login(username, password)
                server.send_message(msg)

            return PublishResult(
                channel=PublishChannel.EMAIL,
                success=True,
                message=f"Email sent to {len(recipients)} recipients",
                details={"recipients": recipients},
            )

        except Exception as e:
            return PublishResult(
                channel=PublishChannel.EMAIL,
                success=False,
                message=f"Email send failed: {str(e)}",
            )

    async def _publish_to_webhook(
        self,
        content: str,
        title: str,
    ) -> PublishResult:
        """Publish via webhook (Feishu/DingTalk/Slack)"""
        webhook_config = self.settings.output.webhook

        if not webhook_config or not webhook_config.get("enabled"):
            return PublishResult(
                channel=PublishChannel.WEBHOOK,
                success=False,
                message="Webhook not configured",
            )

        try:
            import aiohttp

            webhook_url = webhook_config.get("url", "")
            webhook_type = webhook_config.get("type", "feishu")

            if not webhook_url:
                return PublishResult(
                    channel=PublishChannel.WEBHOOK,
                    success=False,
                    message="Webhook URL not configured",
                )

            # 根据类型构建消息体
            payload = self._build_webhook_payload(content, title, webhook_type)

            async with aiohttp.ClientSession() as session:
                async with session.post(
                    webhook_url,
                    json=payload,
                    timeout=aiohttp.ClientTimeout(total=30),
                ) as resp:
                    if resp.status == 200:
                        return PublishResult(
                            channel=PublishChannel.WEBHOOK,
                            success=True,
                            message=f"Webhook sent successfully ({webhook_type})",
                            details={"type": webhook_type},
                        )
                    else:
                        return PublishResult(
                            channel=PublishChannel.WEBHOOK,
                            success=False,
                            message=f"Webhook failed: HTTP {resp.status}",
                        )

        except Exception as e:
            return PublishResult(
                channel=PublishChannel.WEBHOOK,
                success=False,
                message=f"Webhook failed: {str(e)}",
            )

    async def _publish_to_api(
        self,
        content: str,
        title: str,
    ) -> PublishResult:
        """Publish via custom API"""
        api_config = self.settings.output.api

        if not api_config or not api_config.get("enabled"):
            return PublishResult(
                channel=PublishChannel.API,
                success=False,
                message="API not configured",
            )

        try:
            import aiohttp

            api_url = api_config.get("url", "")
            api_key = api_config.get("api_key", "")

            if not api_url:
                return PublishResult(
                    channel=PublishChannel.API,
                    success=False,
                    message="API URL not configured",
                )

            headers = {"Content-Type": "application/json"}
            if api_key:
                headers["Authorization"] = f"Bearer {api_key}"

            payload = {
                "title": title,
                "content": content,
                "timestamp": datetime.now().isoformat(),
            }

            async with aiohttp.ClientSession() as session:
                async with session.post(
                    api_url,
                    json=payload,
                    headers=headers,
                    timeout=aiohttp.ClientTimeout(total=30),
                ) as resp:
                    if resp.status in [200, 201]:
                        return PublishResult(
                            channel=PublishChannel.API,
                            success=True,
                            message="API publish successful",
                        )
                    else:
                        return PublishResult(
                            channel=PublishChannel.API,
                            success=False,
                            message=f"API failed: HTTP {resp.status}",
                        )

        except Exception as e:
            return PublishResult(
                channel=PublishChannel.API,
                success=False,
                message=f"API failed: {str(e)}",
            )

    def _build_webhook_payload(
        self,
        content: str,
        title: str,
        webhook_type: str,
    ) -> dict[str, Any]:
        """Build webhook payload based on type"""
        # 截断内容以适应消息限制
        short_content = content[:2000] + "..." if len(content) > 2000 else content

        if webhook_type == "feishu":
            # 飞书格式
            return {
                "msg_type": "interactive",
                "card": {
                    "header": {
                        "title": {"tag": "plain_text", "content": f"📚 {title}"},
                        "template": "blue",
                    },
                    "elements": [
                        {
                            "tag": "markdown",
                            "content": short_content,
                        }
                    ],
                },
            }

        elif webhook_type == "dingtalk":
            # 钉钉格式
            return {
                "msgtype": "markdown",
                "markdown": {
                    "title": title,
                    "text": f"## {title}\n\n{short_content}",
                },
            }

        elif webhook_type == "slack":
            # Slack格式
            return {
                "text": title,
                "blocks": [
                    {
                        "type": "header",
                        "text": {"type": "plain_text", "text": f"📚 {title}"},
                    },
                    {
                        "type": "section",
                        "text": {"type": "mrkdwn", "text": short_content},
                    },
                ],
            }

        elif webhook_type == "discord":
            # Discord格式
            return {
                "content": f"**{title}**",
                "embeds": [
                    {
                        "description": short_content[:4096],
                        "color": 3447003,
                    }
                ],
            }

        else:
            # 通用格式
            return {
                "title": title,
                "content": short_content,
                "timestamp": datetime.now().isoformat(),
            }

    def _markdown_to_simple_html(self, markdown: str) -> str:
        """Simple markdown to HTML conversion for email"""
        html = f"""
        <html>
        <head>
            <style>
                body {{ font-family: Arial, sans-serif; line-height: 1.6; padding: 20px; }}
                h1 {{ color: #2c3e50; }}
                h2 {{ color: #34495e; }}
                blockquote {{ border-left: 4px solid #3498db; padding-left: 15px; color: #666; }}
            </style>
        </head>
        <body>
            <pre style="white-space: pre-wrap;">{markdown}</pre>
        </body>
        </html>
        """
        return html

    def _get_publish_history(self) -> dict[str, Any]:
        """Get publishing history"""
        return {
            "action": "get_history",
            "history": [r.model_dump() for r in self._publish_history[-50:]],
            "total_count": len(self._publish_history),
            "confidence": 1.0,
        }

    # 便捷方法
    async def publish_report(
        self,
        content: str,
        title: str = "论文分析报告",
        channels: list[str] | None = None,
    ) -> dict[str, Any]:
        """Publish report to specified channels (convenience method)"""
        task = Task(
            name="publish",
            description=f"Publish report: {title[:30]}",
            assigned_to=self.id,
            assigned_by="direct_call",
            input_data={
                "content": content,
                "title": title,
                "channels": channels or ["file"],
                "action": "publish",
            },
        )
        return await self.process_task(task)

    async def publish_to_file(
        self,
        content: str,
        title: str = "报告",
        format_type: str = "markdown",
    ) -> dict[str, Any]:
        """Publish to local file (convenience method)"""
        task = Task(
            name="publish_file",
            description=f"Save report: {title[:30]}",
            assigned_to=self.id,
            assigned_by="direct_call",
            input_data={
                "content": content,
                "title": title,
                "channel": "file",
                "format": format_type,
                "action": "publish_to_channel",
            },
        )
        return await self.process_task(task)
