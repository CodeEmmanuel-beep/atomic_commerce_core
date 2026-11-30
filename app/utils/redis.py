import orjson
from app.database.config import settings
from redis import asyncio as aioredis
from fastapi.encoders import jsonable_encoder

redis_url = settings.REDIS_URL
if redis_url.startswith("rediss://"):
    redis_client = aioredis.from_url(
        redis_url, ssl_cert_reqs=None, decode_responses=True, socket_timeout=15
    )
else:
    redis_client = aioredis.from_url(
        redis_url, decode_responses=True, socket_timeout=15
    )


async def cache_version(key: str, ttl: int = 18000) -> int:
    value = await redis_client.get(key)
    if value is None:
        await redis_client.set(key, 1, ex=ttl, nx=True)
        return 1
    try:
        return int(value)
    except (ValueError, TypeError):
        await redis_client.set(key, 1, ex=ttl)
        return 1


async def cache(key: str):
    value = await redis_client.get(key)
    if value:
        return orjson.loads(value)
    return None


async def cached(key: str, data, ttl=60):
    data = data.model_dump(exclude_none=True, exclude_defaults=True)
    payload = jsonable_encoder(data)
    await redis_client.set(key, orjson.dumps(payload), ex=ttl)


async def product_variant_invalidation(variant_id: int | str | list):
    if isinstance(variant_id, (str, int)):
        variant_id = [variant_id]
    for v_id in variant_id:
        value = await redis_client.incr(f"variant_key:{v_id}")
        await redis_client.expire(f"variant_key:{v_id}", 7300)
    return value


async def product_variants_invalidation(product_id: str | int | list):
    if isinstance(product_id, (str, int)):
        product_id = [product_id]
    for p_id in product_id:
        value = await redis_client.incr(f"product_variant_key:{p_id}")
        await redis_client.expire(f"product_variant_key:{p_id}", 7300)
    return value


async def order_global_invalidation(store_id: int):
    value = await redis_client.incr(f"store_order_key:{store_id}")
    await redis_client.expire(f"store_order_key:{store_id}", 4000)
    return value


async def cart_invalidation(user_id: int):
    cursor = 0
    pattern = f"carts:v*:{user_id}:*"
    delete = False
    while True:
        cursor, keys = await redis_client.scan(cursor=cursor, match=pattern, count=1000)
        if keys:
            await redis_client.unlink(*keys)
            delete = True
        if cursor == 0 or cursor == b"0":
            break
    return delete


async def product_version_invalidation(product_id: str | int | list):
    if isinstance(product_id, (str, int)):
        product_id = [product_id]
    for p_id in product_id:
        value = await redis_client.incr(f"product_key:{p_id}")
        await redis_client.expire(f"product_key:{p_id}", 9000)
    return value


async def cart_global_invalidation(store_id: int):
    value = await redis_client.incr(f"store_cart_key:{store_id}")
    await redis_client.expire(f"store_cart_key:{store_id}", 4000)
    return value


async def member_global_invalidation(store_id: int):
    value = await redis_client.incr(f"store_member_key:{store_id}")
    await redis_client.expire(f"store_member_key:{store_id}", 18100)
    return value


async def order_address_invalidation(user_id: int):
    cursor = 0
    pattern = f"delivery_address:{user_id}:*"
    delete = False
    while True:
        cursor, key = await redis_client.scan(cursor=cursor, match=pattern, count=1000)
        if key:
            redis_client.unlink(*key)
            delete = True
        if cursor == 0 or cursor == b"0":
            break
    return delete
