import asyncio
import time
from collections.abc import Awaitable, Callable
from typing import Any, TypeVar

T = TypeVar("T")


class TTLCache:
    """Async-safe in-memory TTL cache with per-instance lock."""

    def __init__(self, ttl_seconds: int = 60) -> None:
        self._ttl = max(0, ttl_seconds)
        self._store: dict[str, tuple[float, Any]] = {}
        self._lock = asyncio.Lock()

    @property
    def ttl_seconds(self) -> int:
        return self._ttl

    async def get(self, key: str) -> tuple[bool, Any]:
        if self._ttl <= 0:
            return False, None
        async with self._lock:
            entry = self._store.get(key)
            if entry is None:
                return False, None
            expires_at, value = entry
            if time.monotonic() >= expires_at:
                del self._store[key]
                return False, None
            return True, value

    async def set(self, key: str, value: Any) -> None:
        if self._ttl <= 0:
            return
        async with self._lock:
            self._store[key] = (time.monotonic() + self._ttl, value)

    async def get_or_set(self, key: str, loader: Callable[[], Awaitable[T]]) -> T:
        hit, value = await self.get(key)
        if hit:
            return value
        loaded = await loader()
        await self.set(key, loaded)
        return loaded

    async def invalidate(self, key: str | None = None) -> None:
        async with self._lock:
            if key is None:
                self._store.clear()
            else:
                self._store.pop(key, None)
