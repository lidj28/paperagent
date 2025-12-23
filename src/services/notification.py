"""Windows Desktop Notification Service"""
import os
import sys
from datetime import datetime
from enum import Enum
from pathlib import Path
from typing import Optional, Callable
from dataclasses import dataclass

from pydantic import BaseModel


class NotificationType(str, Enum):
    """通知类型"""
    INFO = "info"
    SUCCESS = "success"
    WARNING = "warning"
    ERROR = "error"
    PAPER = "paper"      # 新论文通知
    REPORT = "report"    # 报告生成通知


@dataclass
class NotificationConfig:
    """通知配置"""
    enabled: bool = True
    sound: bool = True
    duration: str = "short"  # "short" or "long"

    # 各类型通知开关
    paper_notifications: bool = True
    report_notifications: bool = True
    error_notifications: bool = True


class NotificationService:
    """Windows桌面通知服务"""

    def __init__(self, app_name: str = "PaperAgent"):
        self.app_name = app_name
        self.config = NotificationConfig()
        self._notifier = None
        self._init_notifier()

    def _init_notifier(self):
        """初始化通知器"""
        if sys.platform != "win32":
            return

        try:
            # 尝试使用 winotify (Windows 10/11)
            from winotify import Notification, audio
            self._notifier = "winotify"
            self._audio = audio
        except ImportError:
            try:
                # 回退到 win10toast
                from win10toast import ToastNotifier
                self._toast = ToastNotifier()
                self._notifier = "win10toast"
            except ImportError:
                # 无可用通知库
                self._notifier = None

    def _get_icon_path(self) -> Optional[str]:
        """获取图标路径"""
        icon_path = Path(__file__).parent.parent / "assets" / "icon.ico"
        if icon_path.exists():
            return str(icon_path)
        return None

    def notify(
        self,
        title: str,
        message: str,
        notification_type: NotificationType = NotificationType.INFO,
        duration: Optional[str] = None,
        on_click: Optional[Callable] = None,
    ) -> bool:
        """发送通知"""
        if not self.config.enabled:
            return False

        if sys.platform != "win32":
            # 非Windows平台，打印到控制台
            print(f"[{notification_type.value.upper()}] {title}: {message}")
            return True

        if self._notifier == "winotify":
            return self._notify_winotify(title, message, notification_type, duration)
        elif self._notifier == "win10toast":
            return self._notify_win10toast(title, message, duration)
        else:
            # 无通知库，使用控制台
            print(f"[{notification_type.value.upper()}] {title}: {message}")
            return True

    def _notify_winotify(
        self,
        title: str,
        message: str,
        notification_type: NotificationType,
        duration: Optional[str] = None,
    ) -> bool:
        """使用winotify发送通知"""
        try:
            from winotify import Notification, audio

            toast = Notification(
                app_id=self.app_name,
                title=title,
                msg=message,
                duration=duration or self.config.duration,
            )

            # 设置图标
            icon = self._get_icon_path()
            if icon:
                toast.set_audio(audio.Default, loop=False)

            # 根据类型添加按钮
            if notification_type == NotificationType.PAPER:
                toast.add_actions(label="查看论文", launch="http://127.0.0.1:8000/papers")
            elif notification_type == NotificationType.REPORT:
                toast.add_actions(label="查看报告", launch="http://127.0.0.1:8000/reports")

            toast.show()
            return True

        except Exception as e:
            print(f"Notification error: {e}")
            return False

    def _notify_win10toast(
        self,
        title: str,
        message: str,
        duration: Optional[str] = None,
    ) -> bool:
        """使用win10toast发送通知"""
        try:
            icon = self._get_icon_path()
            dur = 5 if (duration or self.config.duration) == "short" else 10

            self._toast.show_toast(
                title=title,
                msg=message,
                icon_path=icon,
                duration=dur,
                threaded=True,
            )
            return True

        except Exception as e:
            print(f"Notification error: {e}")
            return False

    # 便捷方法

    def notify_new_papers(self, count: int, source: str = "多个来源"):
        """通知发现新论文"""
        if not self.config.paper_notifications:
            return

        self.notify(
            title="发现新论文",
            message=f"从{source}发现 {count} 篇新论文",
            notification_type=NotificationType.PAPER,
        )

    def notify_paper_highlight(self, title: str, score: float):
        """通知高分论文"""
        if not self.config.paper_notifications:
            return

        self.notify(
            title="推荐阅读",
            message=f"[{score:.1f}分] {title[:50]}...",
            notification_type=NotificationType.PAPER,
        )

    def notify_report_ready(self, report_type: str, title: str):
        """通知报告生成完成"""
        if not self.config.report_notifications:
            return

        type_names = {
            "daily": "日报",
            "weekly": "周报",
            "topic": "专题报告",
        }

        self.notify(
            title=f"{type_names.get(report_type, '报告')}已生成",
            message=title,
            notification_type=NotificationType.REPORT,
        )

    def notify_error(self, error_message: str):
        """通知错误"""
        if not self.config.error_notifications:
            return

        self.notify(
            title="PaperAgent 错误",
            message=error_message[:100],
            notification_type=NotificationType.ERROR,
        )

    def notify_task_complete(self, task_name: str, result: str = "成功"):
        """通知任务完成"""
        self.notify(
            title=f"任务完成: {task_name}",
            message=result,
            notification_type=NotificationType.SUCCESS,
        )


# 全局通知服务实例
_notification_service: Optional[NotificationService] = None


def get_notification_service() -> NotificationService:
    """获取全局通知服务"""
    global _notification_service
    if _notification_service is None:
        _notification_service = NotificationService()
    return _notification_service


def notify(title: str, message: str, notification_type: NotificationType = NotificationType.INFO) -> bool:
    """快捷通知函数"""
    return get_notification_service().notify(title, message, notification_type)
