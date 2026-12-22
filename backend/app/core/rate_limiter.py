"""Shared sliding-window rate limiter with Redis backend and safe local fallback."""

from __future__ import annotations

import logging
import threading
import time
from collections import defaultdict
from typing import Any, Protocol

from backend.app.core.config import get_settings

logger = logging.getLogger("pulsetrace.rate_limiter")


class RateLimiter(Protocol):
    backend_name: str

    def is_limited(self, bucket: str, *, limit: int, window_seconds: int) -> bool: ...

    def hit(self, bucket: str, *, limit: int, window_seconds: int) -> tuple[bool, int]: ...

    def clear(self, bucket: str | None = None) -> None: ...


class InMemorySlidingWindowLimiter:
    """Thread-safe local process sliding-window limiter (single-worker dev/test only)."""

    backend_name = "in_memory"

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._events: dict[str, list[float]] = defaultdict(list)

    def _prune(self, bucket: str, window_seconds: int) -> list[float]:
        now = time.monotonic()
        cutoff = now - float(window_seconds)
        kept = [ts for ts in self._events.get(bucket, []) if ts >= cutoff]
        self._events[bucket] = kept
        return kept

    def is_limited(self, bucket: str, *, limit: int, window_seconds: int) -> bool:
        with self._lock:
            return len(self._prune(bucket, window_seconds)) >= limit

    def hit(self, bucket: str, *, limit: int, window_seconds: int) -> tuple[bool, int]:
        with self._lock:
            kept = self._prune(bucket, window_seconds)
            if len(kept) >= limit:
                return True, window_seconds
            kept.append(time.monotonic())
            self._events[bucket] = kept
            return False, 0

    def clear(self, bucket: str | None = None) -> None:
        with self._lock:
            if bucket is None:
                self._events.clear()
            else:
                self._events.pop(bucket, None)


class RedisSlidingWindowLimiter:
    """Atomic Redis ZSET sliding-window limiter for multi-worker production deployments."""

    backend_name = "redis"

    def __init__(self, redis_url: str, *, client: Any | None = None) -> None:
        if client is not None:
            self._client = client
        else:
            import redis  # type: ignore[import-not-found]

            self._client = redis.Redis.from_url(
                redis_url, decode_responses=True, socket_timeout=2.0
            )

    def _key(self, bucket: str) -> str:
        return f"pulsetrace:rl:{bucket}"

    def is_limited(self, bucket: str, *, limit: int, window_seconds: int) -> bool:
        now = time.time()
        key = self._key(bucket)
        pipe = self._client.pipeline(transaction=True)
        pipe.zremrangebyscore(key, 0, now - window_seconds)
        pipe.zcard(key)
        res = pipe.execute()
        return int(res[1]) >= limit

    def hit(self, bucket: str, *, limit: int, window_seconds: int) -> tuple[bool, int]:
        now = time.time()
        member = f"{now:.6f}-{time.perf_counter_ns()}"
        key = self._key(bucket)
        pipe = self._client.pipeline(transaction=True)
        pipe.zremrangebyscore(key, 0, now - window_seconds)
        pipe.zcard(key)
        count = int(pipe.execute()[1])
        if count >= limit:
            return True, window_seconds
        pipe2 = self._client.pipeline(transaction=True)
        pipe2.zadd(key, {member: now})
        pipe2.expire(key, window_seconds + 5)
        pipe2.execute()
        return False, 0

    def clear(self, bucket: str | None = None) -> None:
        if bucket is not None:
            self._client.delete(self._key(bucket))
        else:
            keys = list(self._client.scan_iter("pulsetrace:rl:*"))
            if keys:
                self._client.delete(*keys)


_limiter_lock = threading.Lock()
_active_limiter: RateLimiter | None = None


def get_rate_limiter() -> RateLimiter:
    """Resolve configured shared limiter; refuses silent in-memory fallback in strict prod."""
    global _active_limiter
    if _active_limiter is not None:
        return _active_limiter

    with _limiter_lock:
        if _active_limiter is not None:
            return _active_limiter
        settings = get_settings()
        if settings.redis_url.strip():
            try:
                _active_limiter = RedisSlidingWindowLimiter(settings.redis_url.strip())
                logger.info("rate_limiter_initialized", extra={"backend": "redis"})
                return _active_limiter
            except Exception as exc:
                if (
                    settings.pulsetrace_env == "production"
                    and not settings.allow_in_memory_rate_limit
                ):
                    raise RuntimeError(
                        "REDIS_URL failed in production and in-memory fallback is disabled."
                    ) from exc
                logger.warning(
                    "redis_rate_limiter_unavailable_falling_back", extra={"error": str(exc)}
                )
        elif settings.pulsetrace_env == "production" and not settings.allow_in_memory_rate_limit:
            raise RuntimeError(
                "Production multi-worker mode requires REDIS_URL for shared rate limiting."
            )
        _active_limiter = InMemorySlidingWindowLimiter()
        return _active_limiter


def set_rate_limiter_for_tests(limiter: RateLimiter | None) -> None:
    global _active_limiter
    with _limiter_lock:
        _active_limiter = limiter


def reset_rate_limits() -> None:
    get_rate_limiter().clear()
