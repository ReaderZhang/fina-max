"""消息渠道抽象。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class DeliveryResult:
    success: bool
    channel: str
    error: str | None = None


class Notifier(Protocol):
    name: str

    def send(self, title: str, message: str) -> DeliveryResult: ...
