"""Redis-backed daily LLM cost guard."""
from datetime import datetime, time, timedelta, timezone

from fastapi import HTTPException
from redis.exceptions import RedisError

from .config import settings
from .redis_client import r


PRICE_INPUT_PER_1K = 0.00015
PRICE_OUTPUT_PER_1K = 0.0006


def _daily_key() -> str:
    today = datetime.now(timezone.utc).date().isoformat()
    return f"agent:cost:{today}"


def _seconds_until_expiry() -> int:
    now = datetime.now(timezone.utc)
    tomorrow = now.date() + timedelta(days=1)
    midnight = datetime.combine(tomorrow, time.min, tzinfo=timezone.utc)
    return max(1, int((midnight - now).total_seconds()) + 86400)


def check_budget() -> None:
    """Reject requests once the shared daily budget has been exhausted."""
    try:
        total_cost = float(r.get(_daily_key()) or 0)
    except RedisError as exc:
        raise HTTPException(status_code=503, detail="Cost guard unavailable") from exc

    if total_cost >= settings.daily_budget_usd:
        raise HTTPException(status_code=402, detail="Daily budget exceeded")


def record_cost(input_tokens: int, output_tokens: int) -> float:
    """Record token-based cost in Redis and reject a request that crosses budget."""
    if input_tokens < 0 or output_tokens < 0:
        raise ValueError("Token counts must be non-negative")

    request_cost = (
        input_tokens / 1000 * PRICE_INPUT_PER_1K
        + output_tokens / 1000 * PRICE_OUTPUT_PER_1K
    )
    key = _daily_key()
    try:
        total_cost = r.incrbyfloat(key, request_cost)
        r.expire(key, _seconds_until_expiry())
    except RedisError as exc:
        raise HTTPException(status_code=503, detail="Cost guard unavailable") from exc

    if total_cost > settings.daily_budget_usd:
        raise HTTPException(status_code=402, detail="Daily budget exceeded")
    return request_cost
