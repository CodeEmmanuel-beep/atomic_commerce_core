import httpx
from fastapi import HTTPException, Request
from app.database.config import settings
import orjson
import time
from app.utils.logger import structured_logger

logger = structured_logger("token_mint")


async def oauth_route(request: Request, redis_client):
    client_ip = request.client.host if request.client else "unknown"
    path = f"{settings.DOMAIN_NAME.rstrip('/')}/platform_auth/issuer"
    payload = {
        "grant_type": settings.ClientCredential,
        "audience": settings.Resource,
        "scope": "store:verify store:auth user:auth",
    }
    try:
        start = time.perf_counter()
        aclient: httpx.AsyncClient = request.app.state.httpx_client
        auth = httpx.BasicAuth(settings.Source, settings.ClientSecret)
        logger.info(
            "requesting oauth token",
            extra={
                "path": path,
                "source": settings.Source,
                "audience": settings.Resource,
                "client_ip": client_ip,
            },
        )
        response = await aclient.post(path, data=payload, auth=auth)
        response.raise_for_status()
        data = response.json()
        raw_ttl = data.get("expires_in")
        ttl = max(int(raw_ttl) - 30, 1) if raw_ttl is not None else 390
        await redis_client.set(
            f"token:{settings.Source}:{settings.Resource}", orjson.dumps(data), ex=ttl
        )
        elapsed = time.perf_counter() - start
        logger.info(
            "oauth token issued and cached",
            extra={
                "duration_ms": round(elapsed * 1000, 2),
                "source": settings.Source,
                "audience": settings.Resource,
                "ttl": ttl,
                "client_ip": client_ip,
            },
        )
        return data
    except httpx.TimeoutException as exc:
        logger.error(
            "oauth upstream timeout",
            extra={
                "path": path,
                "source": settings.Source,
                "audience": settings.Resource,
                "client_ip": client_ip,
                "exception": str(exc),
            },
        )
        raise HTTPException(status_code=504, detail="upstream_timeout") from exc
    except httpx.HTTPStatusError as exc:
        logger.error(
            "oauth upstream bad status",
            extra={
                "path": path,
                "status_code": exc.response.status_code,
                "response_body": response.text[:2000],
                "source": settings.Source,
                "audience": settings.Resource,
                "client_ip": client_ip,
            },
        )
        raise HTTPException(
            status_code=502,
            detail=f"upstream_bad_status_{exc.response.status_code}",
        ) from exc
    except httpx.HTTPError as exc:
        logger.error(
            "oauth upstream unreachable",
            extra={
                "path": path,
                "source": settings.Source,
                "audience": settings.Resource,
                "client_ip": client_ip,
                "exception": str(exc),
            },
        )
        raise HTTPException(status_code=502, detail="upstream_unreachable") from exc
