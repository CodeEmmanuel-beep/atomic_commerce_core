import httpx
from fastapi import HTTPException, Request
import uuid
import time
from app.database.config import settings
from app.utils.logger import structured_logger

logger = structured_logger("m2m_healthcheck")


async def healthchecks(request: Request, redis_client):
    path = f"{settings.DOMAIN_NAME.rstrip('/')}/healthcheck"
    correlation_id = str(uuid.uuid4())
    header = {"X-Request-ID": correlation_id}
    cache_key = f"health:{settings.Resource}"
    try:
        start = time.perf_counter()
        aclient: httpx.AsyncClient = request.app.state.httpx_client
        response = await aclient.get(path, headers=header)
        response.raise_for_status()
        await redis_client.set(cache_key, 1, ex=900)
        elapsed = time.perf_counter() - start
        logger.info(
            "upstream healthcheck passed",
            extra={
                "duration_ms": round(elapsed * 1000, 2),
                "path": path,
                "resource": settings.Resource,
                "correlation_id": correlation_id,
            },
        )
        return response.json()
    except httpx.TimeoutException as exc:
        await redis_client.set(cache_key, 0, ex=30)
        logger.error(
            "upstream healthcheck timeout",
            extra={
                "path": path,
                "resource": settings.Resource,
                "correlation_id": correlation_id,
                "exception": str(exc),
            },
        )
        raise HTTPException(status_code=504, detail="upstream_timeout") from exc
    except httpx.HTTPStatusError as exc:
        await redis_client.set(cache_key, 0, ex=30)
        logger.error(
            "upstream healthcheck bad status",
            extra={
                "path": path,
                "resource": settings.Resource,
                "status_code": exc.response.status_code,
                "response_body": response.text[:2000],
                "correlation_id": correlation_id,
            },
        )
        raise HTTPException(
            status_code=502,
            detail=f"upstream_bad_status_{exc.response.status_code}",
        ) from exc
    except httpx.HTTPError as exc:
        await redis_client.set(cache_key, 0, ex=30)
        logger.error(
            "upstream healthcheck unreachable",
            extra={
                "path": path,
                "resource": settings.Resource,
                "correlation_id": correlation_id,
                "exception": str(exc),
            },
        )
        raise HTTPException(status_code=502, detail="upstream_unreachable") from exc
