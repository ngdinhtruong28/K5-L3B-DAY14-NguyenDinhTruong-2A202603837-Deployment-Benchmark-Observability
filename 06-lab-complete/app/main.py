
"""Production-ready mock AI agent for the Day 14 final project."""

import asyncio
import json
import logging
import time
from contextlib import asynccontextmanager
from datetime import datetime, timezone

from fastapi import Depends, FastAPI, HTTPException, Request
from pydantic import BaseModel, Field

from .auth import verify_api_key
from .cost_guard import check_budget, record_cost
from .rate_limiter import check_rate_limit
from .redis_client import redis_healthy
from utils.mock_llm import ask as llm_ask


# ============================================================
# Structured JSON Logging
# ============================================================

class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        entry = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "message": record.getMessage(),
        }

        for field in (
            "method",
            "path",
            "status_code",
            "duration_ms",
        ):
            if hasattr(record, field):
                entry[field] = getattr(record, field)

        if record.exc_info:
            entry["exception"] = self.formatException(record.exc_info)

        return json.dumps(entry, ensure_ascii=False)


logger = logging.getLogger("production_agent")
logger.setLevel(logging.INFO)
logger.propagate = False

if not logger.handlers:
    handler = logging.StreamHandler()
    handler.setFormatter(JsonFormatter())
    logger.addHandler(handler)


# ============================================================
# FastAPI Lifespan - Graceful Shutdown
# ============================================================

@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("startup")

    try:
        yield
    finally:
        logger.info("shutdown")


app = FastAPI(
    title="Production AI Agent",
    lifespan=lifespan,
)


# ============================================================
# Request Models
# ============================================================

class AskRequest(BaseModel):
    question: str = Field(
        min_length=1,
        max_length=2000,
    )


# ============================================================
# HTTP Request Logging Middleware
# ============================================================

@app.middleware("http")
async def log_request(request: Request, call_next):
    started = time.perf_counter()

    try:
        response = await call_next(request)

    except Exception:
        logger.exception(
            "request_failed",
            extra={
                "method": request.method,
                "path": request.url.path,
                "status_code": 500,
                "duration_ms": round(
                    (time.perf_counter() - started) * 1000,
                    2,
                ),
            },
        )
        raise

    logger.info(
        "request_complete",
        extra={
            "method": request.method,
            "path": request.url.path,
            "status_code": response.status_code,
            "duration_ms": round(
                (time.perf_counter() - started) * 1000,
                2,
            ),
        },
    )

    return response


# ============================================================
# Health Check
# ============================================================

@app.get("/health")
def health():
    return {
        "status": "ok",
    }


# ============================================================
# Readiness Check
# ============================================================

@app.get("/ready")
def ready():
    if not redis_healthy():
        raise HTTPException(
            status_code=503,
            detail="Redis is unavailable",
        )

    return {
        "ready": True,
    }


# ============================================================
# Graceful Shutdown Test Endpoint
# ============================================================

@app.get("/test/slow")
async def slow_request(seconds: int = 5):
    """
    Test graceful shutdown while a request is in progress.

    Example:
        GET /test/slow?seconds=5
    """

    if not 1 <= seconds <= 30:
        raise HTTPException(
            status_code=400,
            detail="seconds must be between 1 and 30",
        )

    logger.info(
        "slow_request_started",
        extra={
            "path": "/test/slow",
        },
    )

    await asyncio.sleep(seconds)

    logger.info(
        "slow_request_completed",
        extra={
            "path": "/test/slow",
        },
    )

    return {
        "status": "completed",
        "seconds": seconds,
    }


# ============================================================
# AI Agent Endpoint
# ============================================================

@app.post("/ask")
def ask(
    body: AskRequest,
    api_key: str = Depends(verify_api_key),
):
    # Rate limiting
    check_rate_limit(api_key)

    # Cost protection
    check_budget()

    # Call mock LLM
    answer = llm_ask(body.question)

    # Record request cost
    request_cost = record_cost(
        input_tokens=max(
            1,
            len(body.question.split()),
        ),
        output_tokens=max(
            1,
            len(answer.split()),
        ),
    )

    return {
        "question": body.question,
        "answer": answer,
        "cost_usd": request_cost,
    }
