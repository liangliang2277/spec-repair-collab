"""Token-bucket rate limiter."""

from __future__ import annotations

import time
from collections.abc import Callable


class TokenBucketLimiter:
    def __init__(
        self,
        capacity: float,
        refill_rate: float,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.capacity = float(capacity)
        self.refill_rate = float(refill_rate)
        self._clock = clock
        self._tokens = float(capacity)
        self._last_refill = float(clock())

    def _refill(self) -> None:
        now = float(self._clock())
        elapsed = now - self._last_refill
        self._tokens = self._tokens + elapsed * self.refill_rate
        self._last_refill = now

    def allow(self, cost: float = 1.0) -> bool:
        self._refill()
        if self._tokens >= cost:
            self._tokens -= cost
            return True
        return False

    def time_until_allowed(self, cost: float = 1.0) -> float:
        self._refill()
        return (cost - self._tokens) / self.refill_rate
