"""消息渠道测试（不实际发通知）。"""

from __future__ import annotations

from types import SimpleNamespace

from investment_assistant.messaging.base import DeliveryResult
from investment_assistant.messaging.macos import MacOSNotifier
from investment_assistant.messaging.notifier import CompositeNotifier


class FakeNotifier:
    def __init__(self, name: str, success: bool) -> None:
        self.name = name
        self.success = success
        self.calls: list[tuple[str, str]] = []

    def send(self, title: str, message: str) -> DeliveryResult:
        self.calls.append((title, message))
        return DeliveryResult(self.success, self.name, None if self.success else "bad")


def test_macos_notifier_success(monkeypatch) -> None:
    def fake_run(*args, **kwargs):
        return SimpleNamespace(returncode=0, stderr="")

    monkeypatch.setattr("investment_assistant.messaging.macos.subprocess.run", fake_run)
    result = MacOSNotifier().send('标题"引号"', "正文\\反斜杠")
    assert result.success is True
    assert result.channel == "macos"


def test_macos_notifier_failure(monkeypatch) -> None:
    def fake_run(*args, **kwargs):
        return SimpleNamespace(returncode=1, stderr="not allowed")

    monkeypatch.setattr("investment_assistant.messaging.macos.subprocess.run", fake_run)
    result = MacOSNotifier().send("标题", "正文")
    assert result.success is False
    assert "not allowed" in (result.error or "")


def test_composite_falls_back() -> None:
    first = FakeNotifier("first", False)
    second = FakeNotifier("second", True)
    result = CompositeNotifier([first, second]).send("标题", "正文")
    assert result.success is True
    assert result.channel == "second"
    assert len(first.calls) == 1
    assert len(second.calls) == 1


def test_composite_all_fail() -> None:
    result = CompositeNotifier(
        [FakeNotifier("a", False), FakeNotifier("b", False)]
    ).send("标题", "正文")
    assert result.success is False
    assert "a" in (result.error or "") and "b" in (result.error or "")
