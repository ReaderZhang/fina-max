"""Bark 推送渠道（iPhone）。"""

from __future__ import annotations

import urllib.parse

import httpx

from investment_assistant.messaging.base import DeliveryResult

BARK_BASE_URL = "https://api.day.app"


class BarkNotifier:
    name = "bark"

    def __init__(
        self,
        key: str,
        *,
        base_url: str = BARK_BASE_URL,
        timeout: float = 15.0,
    ) -> None:
        self.key = key.strip()
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout

    def send(self, title: str, message: str) -> DeliveryResult:
        if not self.key:
            return DeliveryResult(False, self.name, "缺少 BARK_KEY")
        url = (
            f"{self.base_url}/{urllib.parse.quote(self.key)}/"
            f"{urllib.parse.quote(title)}/{urllib.parse.quote(message)}"
        )
        try:
            with httpx.Client(trust_env=False, timeout=self.timeout) as client:
                response = client.get(url, params={"group": "fina-max"})
                response.raise_for_status()
                payload = response.json()
        except (httpx.HTTPError, ValueError) as exc:
            return DeliveryResult(False, self.name, f"{type(exc).__name__}: {exc}")
        if not isinstance(payload, dict) or payload.get("code") != 200:
            return DeliveryResult(False, self.name, str(payload)[:200])
        return DeliveryResult(True, self.name)
