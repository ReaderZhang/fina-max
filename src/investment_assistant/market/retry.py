"""重试与限流工具。"""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import TypeVar

T = TypeVar("T")


@dataclass
class RetryPolicy:
    """指数退避重试。"""

    attempts: int = 3
    base_delay: float = 1.0
    max_delay: float = 8.0
    sleep: Callable[[float], None] = field(default=time.sleep)

    def run(self, func: Callable[..., T], *args, **kwargs) -> T:
        if self.attempts < 1:
            raise ValueError("attempts 必须 >= 1")
        last_error: Exception | None = None
        for attempt in range(1, self.attempts + 1):
            try:
                return func(*args, **kwargs)
            except Exception as exc:
                last_error = exc
                if attempt == self.attempts:
                    break
                delay = min(self.max_delay, self.base_delay * (2 ** (attempt - 1)))
                self.sleep(delay)
        if last_error is None:  # pragma: no cover
            raise RuntimeError("重试失败但没有异常")
        raise last_error


class RateLimiter:
    """简单的请求间隔限制。"""

    def __init__(
        self,
        min_interval: float = 0.0,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.min_interval = max(0.0, min_interval)
        self._clock = clock
        self._sleep = sleep
        self._last: float | None = None

    def wait(self) -> None:
        if self._last is None:
            self._last = self._clock()
            return
        elapsed = self._clock() - self._last
        remaining = self.min_interval - elapsed
        if remaining > 0:
            self._sleep(remaining)
        self._last = self._clock()
