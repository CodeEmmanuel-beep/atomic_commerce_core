import httpx
from fastapi import HTTPException, Request
from app.database.config import settings
from app.utils.redis import redis_client
import orjson


async def oauth_route(request: Request):
    path = f"{settings.DOMAIN_NAME.rstrip('/')}/token_issuer"
    payload = {
        "grant_type": settings.ClientCredential,
        "client_id": settings.Source,
        "audience": settings.Resource,
        "client_secret": settings.ClientSecret,
        "scope": "store:auth",
    }
    try:
        aclient: httpx.AsyncClient = request.app.state.httpx_client
        response = await aclient.post(path, json=payload)
        response.raise_for_status()
        data = response.json()
        raw_ttl = data.get("expires_in")
        ttl = max(int(raw_ttl) - 30, 1) if raw_ttl is not None else 390
        await redis_client.set(
            f"token:{settings.Source}:{settings.Resource}", orjson.dumps(data), ex=ttl
        )
        return data
    except httpx.TimeoutException as exc:
        raise HTTPException(status_code=504, detail="upstream_timeout") from exc
    except httpx.HTTPStatusError as exc:
        raise HTTPException(
            status_code=502,
            detail=f"upstream_bad_status_{exc.response.status_code}",
        ) from exc
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=502, detail="upstream_unreachable") from exc
