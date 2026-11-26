"""Redis-backed sliding-window rate limiting."""
import hashlib
import time
import uuid

from fastapi import HTTPException
from redis.exceptions import RedisError

from .config import settings
from .redis_client import r


_SLIDING_WINDOW_SCRIPT = """
local key = KEYS[1]
local now_ms = tonumber(ARGV[1])
local window_ms = tonumber(ARGV[2])
local max_requests = tonumber(ARGV[3])
local member = ARGV[4]

redis.call('ZREMRANGEBYSCORE', key, '-inf', now_ms - window_ms)
local count = redis.call('ZCARD', key)
if count >= max_requests then
    local oldest = redis.call('ZRANGE', key, 0, 0, 'WITHSCORES')
    local retry_ms = tonumber(oldest[2]) + window_ms - now_ms
    return {0, math.max(1, math.ceil(retry_ms / 1000))}
end

redis.call('ZADD', key, now_ms, member)
redis.call('EXPIRE', key, math.ceil(window_ms / 1000))
return {1, max_requests - count - 1}
"""


def check_rate_limit(key: str) -> None:
    """Atomically allow a request if the API key is under its 60-second limit."""
    key_digest = hashlib.sha256(key.encode("utf-8")).hexdigest()
    now_ms = int(time.time() * 1000)
    window_ms = 60_000
    member = f"{now_ms}:{uuid.uuid4().hex}"

    try:
        allowed, retry_after = r.eval(
            _SLIDING_WINDOW_SCRIPT,
            1,
            f"agent:rate:{key_digest}",
            now_ms,
            window_ms,
            settings.rate_limit_per_minute,
            member,
        )
    except RedisError as exc:
        raise HTTPException(status_code=503, detail="Rate limiter unavailable") from exc

    if int(allowed) == 0:
        raise HTTPException(
            status_code=429,
            detail="Rate limit exceeded",
            headers={"Retry-After": str(int(retry_after))},
        )
