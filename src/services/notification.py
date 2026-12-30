"""桌面通知和调度任务的可选通知渠道。"""

import asyncio
import logging
import smtplib
import ssl
import sys
from email.message import EmailMessage
from pathlib import Path
from typing import Optional


class NotificationService:
    """向可用的 Windows 桌面通知组件提交消息。"""

    def __init__(self, app_name: str = "PaperAgent"):
        self.app_name = app_name
        self._notification = None
        self._toast = None
        self._init_notifier()

    def _init_notifier(self):
        if sys.platform != "win32":
            return
        try:
            from winotify import Notification

            self._notification = Notification
        except ImportError:
            try:
                from win10toast import ToastNotifier
            except ImportError:
                return
            self._toast = ToastNotifier()

    def notify(self, title: str, message: str) -> bool:
        try:
            if self._notification is not None:
                self._notification(app_id=self.app_name, title=title, msg=message, duration="short").show()
                return True
            if self._toast is not None:
                icon = Path(__file__).parent.parent / "assets" / "icon.ico"
                self._toast.show_toast(
                    title=title, msg=message, icon_path=str(icon) if icon.is_file() else None,
                    duration=5, threaded=True,
                )
                return True
        except Exception as exc:
            logging.getLogger(__name__).warning("桌面通知发送失败 (%s)", type(exc).__name__)
        return False


# 全局通知服务实例
_notification_service: Optional[NotificationService] = None


def get_notification_service() -> NotificationService:
    """获取全局通知服务"""
    global _notification_service
    if _notification_service is None:
        _notification_service = NotificationService()
    return _notification_service


def _send_task_email(config: dict, title: str, message: str):
    mail = EmailMessage()
    mail["Subject"] = title
    mail["From"] = config["username"]
    mail["To"] = ", ".join(config["recipients"])
    mail.set_content(message)
    port = int(config.get("smtp_port", 587))
    context = ssl.create_default_context()
    if port == 465:
        connection = smtplib.SMTP_SSL(config["smtp_server"], port, timeout=10, context=context)
    else:
        connection = smtplib.SMTP(config["smtp_server"], port, timeout=10)
    with connection as server:
        if port != 465:
            server.starttls(context=context)
        server.login(config["username"], config["password"])
        server.send_message(mail)


async def notify_task(db, task: dict, success: bool) -> None:
    """仅发送任务名称和状态。通知异常不能改变任务本身的执行结果。"""
    if task.get("taskType") == "cleanup":
        return
    logger = logging.getLogger(__name__)
    try:
        channels = db.general_settings().get("notifications", {})
    except Exception as exc:
        logger.warning("无法读取通知设置 (%s)", type(exc).__name__)
        return
    title = "PaperAgent 任务已完成" if success else "PaperAgent 任务失败"
    message = task.get("name") or task["id"]
    for channel in ("desktop", "email", "webhook"):
        if not channels.get(channel):
            continue
        try:
            if channel == "desktop":
                sent = await asyncio.to_thread(get_notification_service().notify, title, message)
                if not sent:
                    logger.warning("系统桌面通知不可用")
            elif channel == "email":
                await asyncio.to_thread(_send_task_email, db.settings.output.email, title, message)
            else:
                import httpx
                async with httpx.AsyncClient(timeout=10) as client:
                    response = await client.post(channels["webhook"], json={"text": f"{title} · {message}"})
                    response.raise_for_status()
        except Exception as exc:
            logger.warning("%s 通知发送失败 (%s)", channel, type(exc).__name__)
