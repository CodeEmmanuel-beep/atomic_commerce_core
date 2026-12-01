import httpx
from fastapi import HTTPException, Request
import uuid
from app.database.config import settings
from app.utils.redis import redis_client


async def healthchecks(request: Request):
    path = f"{settings.DOMAIN_NAME.rstrip('/')}/healthcheck"
    correlation_id = str(uuid.uuid4())
    header = {"X-Request-ID": correlation_id}
    try:
        aclient: httpx.AsyncClient = request.app.state.httpx_client
        response = await aclient.get(path, headers=header)
        response.raise_for_status()
        await redis_client.set(f"health:{settings.Resource}", 1, ex=1800)
        return response.json()
    except httpx.TimeoutException as exc:
        raise HTTPException(status_code=504, detail="upstream_timeout") from exc
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=502, detail="upstream_unreachable") from exc
