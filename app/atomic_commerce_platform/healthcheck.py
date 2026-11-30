import httpx
from fastapi import HTTPException
import uuid
from app.database.config import settings
from app.utils.redis import redis_client


async def healthcheck():
    base_url = settings.DOMAIN_NAME
    path = "/healthcheck"
    correlation_id = str(uuid.uuid4())
    header = {"X-Request-ID": correlation_id}
    try:
        async with httpx.AsyncClient(
            base_url=base_url, timeout=httpx.Timeout(5.0)
        ) as aclient:
            response = await aclient.get(path, headers=header)
            response.raise_for_status()
            await redis_client.set("healthcheck", 1, ttl=7200)
            return response.json()
    except httpx.TimeoutException as exc:
        raise HTTPException(status_code=504, detail="upstream_timeout") from exc
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=502, detail="upstream_unreachable") from exc
