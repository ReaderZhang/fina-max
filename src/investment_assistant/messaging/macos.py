"""macOS 系统通知渠道。"""

from __future__ import annotations

import subprocess

from investment_assistant.messaging.base import DeliveryResult


def _applescript_escape(value: str) -> str:
    return value.replace("\\", "\\\\").replace('"', '\\"')


class MacOSNotifier:
    name = "macos"

    def __init__(self, timeout: float = 15.0, sound: str | None = None) -> None:
        self.timeout = timeout
        self.sound = sound

    def send(self, title: str, message: str) -> DeliveryResult:
        script = (
            f'display notification "{_applescript_escape(message)}" '
            f'with title "{_applescript_escape(title)}"'
        )
        if self.sound:
            script += f' sound name "{_applescript_escape(self.sound)}"'
        try:
            result = subprocess.run(
                ["osascript", "-e", script],
                capture_output=True,
                text=True,
                timeout=self.timeout,
                check=False,
            )
        except (OSError, subprocess.SubprocessError) as exc:
            return DeliveryResult(False, self.name, f"{type(exc).__name__}: {exc}")
        if result.returncode != 0:
            return DeliveryResult(False, self.name, result.stderr.strip() or "osascript 失败")
        return DeliveryResult(True, self.name)
