import httpx
from fastapi import HTTPException, Request
from app.database.config import settings
import orjson
import uuid
import time
import asyncio
from app.atomic_commerce_platform.healthcheck import healthchecks
from app.atomic_commerce_platform.token_mint import oauth_route
from app.utils.logger import structured_logger

logger = structured_logger("resource_server")

COMPARE_AND_DELETE = """if redis.call("get", KEYS[1])==ARGV[1] then
                    return redis.call("del", KEYS[1])
                else
                    return 0
                end"""


async def get_token(lock_key, lock_id, cache_key, request, redis_client):
    acquired = await redis_client.set(lock_key, lock_id, nx=True, ex=10)
    if acquired:
        logger.info(
            "token lock acquired",
            extra={"lock_key": lock_key, "cache_key": cache_key},
        )
        try:
            raw = await redis_client.get(cache_key)
            if raw is not None:
                logger.info(
                    "token cache hit inside lock", extra={"cache_key": cache_key}
                )
                data = orjson.loads(raw)
            else:
                logger.info(
                    "token cache miss; minting new token",
                    extra={"cache_key": cache_key},
                )
                start = time.perf_counter()
                data = await oauth_route(request, redis_client)
                elapsed = time.perf_counter() - start
                logger.info(
                    "new token minted",
                    extra={"duration_ms": round(elapsed * 1000, 2)},
                )
        finally:
            await redis_client.eval(COMPARE_AND_DELETE, 1, lock_key, lock_id)
    else:
        logger.info(
            "waiting for token lock",
            extra={"lock_key": lock_key, "cache_key": cache_key},
        )
        data = None
        for attempt in range(60):
            await asyncio.sleep(0.05)
            raw = await redis_client.get(cache_key)
            if raw is not None:
                logger.info(
                    "token populated while waiting",
                    extra={"cache_key": cache_key, "wait_attempts": attempt + 1},
                )
                data = orjson.loads(raw)
                break
        if data is None:
            logger.error(
                "token lock wait timeout",
                extra={"lock_key": lock_key, "cache_key": cache_key},
            )
            raise HTTPException(status_code=504, detail="token_lock_timeout")
    return data


async def store_permission(user_id, store_id, request: Request, redis_client):
    health_check = await redis_client.get(f"health:{settings.Resource}")
    if health_check not in (b"1", "1"):
        await healthchecks(request, redis_client)
    access_token = None
    cache_key = f"token:{settings.Source}:{settings.Resource}"
    raw = await redis_client.get(cache_key)
    lock_key = f"lock:{settings.Source}:{settings.Resource}"
    lock_id = str(uuid.uuid4())
    if raw is None:
        logger.info("token cache miss", extra={"cache_key": cache_key})
        data = await get_token(lock_key, lock_id, cache_key, request, redis_client)
    else:
        logger.info("token cache hit", extra={"cache_key": cache_key})
        data = orjson.loads(raw)
    access_token = data.get("access_token")
    if not access_token:
        logger.error("missing access_token in payload", extra={"cache_key": cache_key})
        raise HTTPException(status_code=502, detail="missing_access_token")
    payload = {
        "user_id": user_id,
        "store_id": store_id,
    }
    for attempt in range(2):
        try:
            start = time.perf_counter()
            headers = {"Authorization": f"Bearer {access_token}"}
            aclient: httpx.AsyncClient = request.app.state.httpx_client
            response = await aclient.get(
                settings.InternalStoreAuth,
                params=payload,
                headers=headers,
            )
            response.raise_for_status()
            elapsed = time.perf_counter() - start
            logger.info(
                "store permission check succeeded",
                extra={
                    "duration_ms": round(elapsed * 1000, 2),
                    "user_id": user_id,
                    "store_id": store_id,
                    "attempt": attempt + 1,
                },
            )
            return response.json()
        except httpx.TimeoutException as exc:
            logger.error(
                "store permission upstream timeout",
                extra={
                    "user_id": user_id,
                    "store_id": store_id,
                    "attempt": attempt + 1,
                    "exception": str(exc),
                },
            )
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
                        lock_key, str(uuid.uuid4()), cache_key, request, redis_client
                    )
                else:
                    latest_raw = await redis_client.get(cache_key)
                    if latest_raw is None:
                        refreshed = await get_token(
                            lock_key,
                            str(uuid.uuid4()),
                            cache_key,
                            request,
                            redis_client,
                        )
                    else:
                        refreshed = orjson.loads(latest_raw)
                access_token = refreshed.get("access_token")
                if not access_token:
                    raise HTTPException(status_code=502, detail="token_refresh_failed")
                continue
            logger.error(
                "store permission upstream bad status",
                extra={
                    "user_id": user_id,
                    "store_id": store_id,
                    "status_code": status,
                    "response_body": response.text[:2000],
                    "attempt": attempt + 1,
                },
            )
            raise HTTPException(
                status_code=502,
                detail=f"upstream_bad_status_{exc.response.status_code}",
            ) from exc
        except httpx.HTTPError as exc:
            logger.error(
                "store permission upstream unreachable",
                extra={
                    "user_id": user_id,
                    "store_id": store_id,
                    "attempt": attempt + 1,
                    "exception": str(exc),
                },
            )
            raise HTTPException(status_code=502, detail="upstream_unreachable") from exc


async def store_exist(store_id, request: Request, redis_client):
    health_check = await redis_client.get(f"health:{settings.Resource}")
    if health_check not in (b"1", "1"):
        await healthchecks(request, redis_client)
    access_token = None
    cache_key = f"token:{settings.Source}:{settings.Resource}"
    raw = await redis_client.get(cache_key)
    lock_key = f"lock:{settings.Source}:{settings.Resource}"
    lock_id = str(uuid.uuid4())
    if raw is None:
        logger.info("token cache miss", extra={"cache_key": cache_key})
        data = await get_token(lock_key, lock_id, cache_key, request, redis_client)
    else:
        logger.info("token cache hit", extra={"cache_key": cache_key})
        data = orjson.loads(raw)
    access_token = data.get("access_token")
    if not access_token:
        logger.error("missing access_token in payload", extra={"cache_key": cache_key})
        raise HTTPException(status_code=502, detail="missing_access_token")
    payload = {
        "store_id": store_id,
    }
    for attempt in range(2):
        try:
            start = time.perf_counter()
            headers = {"Authorization": f"Bearer {access_token}"}
            aclient: httpx.AsyncClient = request.app.state.httpx_client
            response = await aclient.get(
                settings.InternalStoreAuth1,
                params=payload,
                headers=headers,
            )
            response.raise_for_status()
            elapsed = time.perf_counter() - start
            logger.info(
                "store permission check succeeded",
                extra={
                    "duration_ms": round(elapsed * 1000, 2),
                    "store_id": store_id,
                    "attempt": attempt + 1,
                },
            )
            return response.json()
        except httpx.TimeoutException as exc:
            logger.error(
                "store exist upstream timeout",
                extra={
                    "store_id": store_id,
                    "attempt": attempt + 1,
                    "exception": str(exc),
                },
            )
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
                        lock_key, str(uuid.uuid4()), cache_key, request, redis_client
                    )
                else:
                    latest_raw = await redis_client.get(cache_key)
                    if latest_raw is None:
                        refreshed = await get_token(
                            lock_key,
                            str(uuid.uuid4()),
                            cache_key,
                            request,
                            redis_client,
                        )
                    else:
                        refreshed = orjson.loads(latest_raw)
                access_token = refreshed.get("access_token")
                if not access_token:
                    raise HTTPException(status_code=502, detail="token_refresh_failed")
                continue
            logger.error(
                "store exist upstream bad status",
                extra={
                    "store_id": store_id,
                    "status_code": status,
                    "response_body": response.text[:2000],
                    "attempt": attempt + 1,
                },
            )
            raise HTTPException(
                status_code=502,
                detail=f"upstream_bad_status_{exc.response.status_code}",
            ) from exc
        except httpx.HTTPError as exc:
            logger.error(
                "store exist upstream unreachable",
                extra={
                    "store_id": store_id,
                    "attempt": attempt + 1,
                    "exception": str(exc),
                },
            )
            raise HTTPException(status_code=502, detail="upstream_unreachable") from exc
