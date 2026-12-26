"""Atomic Redis token-bucket rate limiter with bounded in-memory fallback."""

from __future__ import annotations

import math
import time
from collections import OrderedDict
from dataclasses import dataclass

import structlog
from fastapi import Request

from app.infrastructure.redis.client import RedisClientManager

logger = structlog.get_logger(__name__)

_BUCKET_LUA = """
local key = KEYS[1]
local capacity = tonumber(ARGV[1])
local refill_rate = tonumber(ARGV[2])
local now = tonumber(ARGV[3])
local requested = tonumber(ARGV[4])
local ttl = tonumber(ARGV[5])

local data = redis.call("HMGET", key, "tokens", "last_refill")
local tokens = tonumber(data[1])
local last_refill = tonumber(data[2])

if tokens == nil or last_refill == nil then
    tokens = capacity
    last_refill = now
else
    local elapsed = math.max(0, now - last_refill)
    tokens = math.min(capacity, tokens + elapsed * refill_rate)
    last_refill = now
end

if tokens >= requested then
    tokens = tokens - requested
    redis.call("HMSET", key, "tokens", tokens, "last_refill", last_refill)
    redis.call("EXPIRE", key, ttl)
    return {1, 0}
else
    local deficit = requested - tokens
    local retry_after = math.ceil(deficit / refill_rate)
    redis.call("HMSET", key, "tokens", tokens, "last_refill", last_refill)
    redis.call("EXPIRE", key, ttl)
    return {0, retry_after}
end
"""


@dataclass
class _MemoryBucket:
    tokens: float
    last_refill: float


class RateLimiter:
    """Distributed Redis token-bucket rate limiter with local fallback."""

    def __init__(
        self,
        redis_manager: RedisClientManager,
        *,
        max_fallback_keys: int = 10_000,
    ) -> None:
        self._redis_manager = redis_manager
        self._max_fallback_keys = max_fallback_keys
        self._fallback_buckets: OrderedDict[str, _MemoryBucket] = OrderedDict()

    async def check_limit(
        self,
        *,
        key: str,
        capacity: int,
        refill_per_sec: float,
        requested: int = 1,
    ) -> tuple[bool, int]:
        """Consume tokens from the bucket; return (allowed, retry_after_seconds)."""
        ttl = max(60, math.ceil((capacity / refill_per_sec) * 2))
        now = time.time()
        client = self._redis_manager.get_client()

        if client is not None:
            try:
                res = await client.eval(  # type: ignore[misc]
                    _BUCKET_LUA,
                    1,
                    key,
                    str(capacity),
                    str(refill_per_sec),
                    str(now),
                    str(requested),
                    str(ttl),
                )
                allowed = int(res[0]) == 1
                retry_after = int(res[1])
                return allowed, retry_after
            except Exception as exc:
                logger.warning(
                    "rate_limiter_redis_fallback",
                    error_type=type(exc).__name__,
                )

        return self._check_memory_fallback(
            key=key,
            capacity=capacity,
            refill_per_sec=refill_per_sec,
            requested=requested,
            now=time.monotonic(),
        )

    def _check_memory_fallback(
        self,
        *,
        key: str,
        capacity: int,
        refill_per_sec: float,
        requested: int,
        now: float,
    ) -> tuple[bool, int]:
        bucket = self._fallback_buckets.get(key)
        if bucket is None:
            if len(self._fallback_buckets) >= self._max_fallback_keys:
                self._fallback_buckets.popitem(last=False)
            bucket = _MemoryBucket(tokens=float(capacity), last_refill=now)
            self._fallback_buckets[key] = bucket
        else:
            self._fallback_buckets.move_to_end(key)
            elapsed = max(0.0, now - bucket.last_refill)
            bucket.tokens = min(float(capacity), bucket.tokens + elapsed * refill_per_sec)
            bucket.last_refill = now

        if bucket.tokens >= requested:
            bucket.tokens -= requested
            return True, 0

        deficit = requested - bucket.tokens
        retry_after = max(1, math.ceil(deficit / refill_per_sec))
        return False, retry_after


def extract_client_ip(request: Request, trusted_proxy_ips: list[str]) -> str:
    """Resolve client IP without trusting arbitrary X-Forwarded-For headers."""
    peer_ip = request.client.host if request.client else "unknown"
    if peer_ip in trusted_proxy_ips:
        forwarded_for = request.headers.get("x-forwarded-for")
        if forwarded_for:
            first_hop = forwarded_for.split(",")[0].strip()
            if first_hop:
                return first_hop
    return peer_ip
