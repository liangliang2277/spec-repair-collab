"""In-memory LRU cache with per-entry TTL."""

from __future__ import annotations

import time
from collections import OrderedDict
from collections.abc import Callable
from typing import Any


class LRUTTLCache:
    def __init__(
        self,
        capacity: int,
        default_ttl: float = 60.0,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.capacity = capacity
        self.default_ttl = default_ttl
        self._clock = clock
        self._data: OrderedDict[str, tuple[Any, float]] = OrderedDict()
        self.hits = 0
        self.misses = 0
        self.evictions = 0

    def _is_expired(self, expires_at: float, now: float) -> bool:
        return now > expires_at

    def get(self, key: str, default: Any = None) -> Any:
        item = self._data.get(key)
        if item is None:
            self.misses += 1
            return default
        value, expires_at = item
        if self._is_expired(expires_at, self._clock()):
            del self._data[key]
            self.misses += 1
            return default
        self._data.move_to_end(key)
        self.hits += 1
        return value

    def put(self, key: str, value: Any, ttl: float | None = None) -> None:
        effective_ttl = self.default_ttl if ttl is None else ttl
        now = self._clock()
        expires_at = now + effective_ttl
        if key in self._data:
            self._data[key] = (value, expires_at)
            return
        if len(self._data) >= self.capacity:
            self._data.popitem(last=False)
            self.evictions += 1
        self._data[key] = (value, expires_at)

    def __len__(self) -> int:
        return len(self._data)
