import httpx
from fastapi import HTTPException, Request
from app.database.config import settings
from app.utils.redis import redis_client
import orjson
import uuid
import asyncio
from app.atomic_commerce_platform.healthcheck import healthchecks
from app.atomic_commerce_platform.token_mint import oauth_route

COMPARE_AND_DELETE = """if redis.call("get", KEYS[1])==ARGV[1] then
                    return redis.call("del", KEYS[1])
                else
                    return 0
                end"""


async def get_token(lock_key, lock_id, cache_key, request):
    acquired = await redis_client.set(lock_key, lock_id, nx=True, ex=10)
    if acquired:
        try:
            raw = await redis_client.get(cache_key)
            if raw is not None:
                data = orjson.loads(raw)
            else:
                data = await oauth_route(request)
        finally:
            await redis_client.eval(COMPARE_AND_DELETE, 1, lock_key, lock_id)
    else:
        data = None
        for _ in range(10):
            await asyncio.sleep(0.05)
            raw = await redis_client.get(cache_key)
            if raw is not None:
                data = orjson.loads(raw)
                break
        if data is None:
            raise HTTPException(status_code=504, detail="token_lock_timeout")
    return data


async def store_permission(user_id, store_id, request: Request):
    if not await redis_client.exists(f"health:{settings.Resource}"):
        await healthchecks(request)
    access_token = None
    cache_key = f"token:{settings.Source}:{settings.Resource}"
    raw = await redis_client.get(cache_key)
    lock_key = f"lock:{settings.Source}:{settings.Resource}"
    lock_id = str(uuid.uuid4())
    if raw is None:
        data = await get_token(lock_key, lock_id, cache_key, request)
    else:
        data = orjson.loads(raw)
    access_token = data.get("access_token")
    if not access_token:
        raise HTTPException(status_code=502, detail="missing_access_token")
    payload = {
        "user_id": user_id,
        "store_id": store_id,
        "scope": "store:auth",
        "audience": settings.Resource,
    }
    for attempt in range(2):
        try:
            headers = {"Authorization": f"Bearer {access_token}"}
            aclient: httpx.AsyncClient = request.app.state.httpx_client
            response = await aclient.post(
                f"{settings.DOMAIN_NAME.rstrip('/')}/{settings.InternalStoreAuth}",
                data=payload,
                headers=headers,
            )
            response.raise_for_status()
            return response.json()
        except httpx.TimeoutException as exc:
            raise HTTPException(status_code=504, detail="upstream_timeout") from exc
        except httpx.HTTPStatusError as exc:
            status = exc.response.status_code
            if status == 401 and attempt == 0:
                if (
                    await redis_client.eval(
                        COMPARE_AND_DELETE, 1, cache_key, orjson.dumps(data)
                    )
                    == 1
                ):
                    refreshed = await get_token(
                        lock_key, str(uuid.uuid4()), cache_key, request
                    )
                else:
                    latest_raw = await redis_client.get(cache_key)
                    if latest_raw is None:
                        refreshed = await get_token(
                            lock_key, str(uuid.uuid4()), cache_key, request
                        )
                    else:
                        refreshed = orjson.loads(latest_raw)
                access_token = refreshed.get("access_token")
                if not access_token:
                    raise HTTPException(status_code=502, detail="token_refresh_failed")
                continue
            raise HTTPException(
                status_code=502,
                detail=f"upstream_bad_status_{exc.response.status_code}",
            ) from exc
        except httpx.HTTPError as exc:
            raise HTTPException(status_code=502, detail="upstream_unreachable") from exc
