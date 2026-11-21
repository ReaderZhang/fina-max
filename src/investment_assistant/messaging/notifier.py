"""消息渠道组合与默认工厂。"""

from __future__ import annotations

from investment_assistant.config import SecretStore, Settings
from investment_assistant.messaging.bark import BarkNotifier
from investment_assistant.messaging.base import DeliveryResult, Notifier
from investment_assistant.messaging.macos import MacOSNotifier


class CompositeNotifier:
    """按顺序尝试多个渠道；任一成功即停止。"""

    name = "composite"

    def __init__(self, notifiers: list[Notifier]) -> None:
        if not notifiers:
            raise ValueError("至少需要一个消息渠道")
        self.notifiers = notifiers

    def send(self, title: str, message: str) -> DeliveryResult:
        errors: list[str] = []
        for notifier in self.notifiers:
            result = notifier.send(title, message)
            if result.success:
                return result
            errors.append(f"{notifier.name}: {result.error or '失败'}")
        channel = ",".join(notifier.name for notifier in self.notifiers)
        return DeliveryResult(False, channel, "；".join(errors))


def build_notifier(
    settings: Settings,
    secrets: SecretStore | None = None,
) -> Notifier:
    """按配置构建渠道。macOS 始终保留；Bark 需要 key。"""
    secrets = secrets or SecretStore()
    channels = [channel.lower() for channel in settings.messaging.channels]
    notifiers: list[Notifier] = []
    if "macos" in channels or not channels:
        notifiers.append(MacOSNotifier())
    bark_key = secrets.get(settings.messaging.bark_key_env)
    if bark_key and "bark" in channels:
        notifiers.append(BarkNotifier(bark_key))
    if not notifiers:
        notifiers.append(MacOSNotifier())
    return CompositeNotifier(notifiers)
