import orjson
from fastapi import Request, status, HTTPException
from fastapi.encoders import jsonable_encoder


def get_redis_client(request: Request):
    client = getattr(request.app.state, "redis_client", None)
    if client is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="redis client is not initialized",
        )
    return client


async def cache_version(request, key: str, ttl: int = 18000) -> int:
    redis = request.app.state.redis_client
    value = await redis.get(key)
    if value is None:
        await redis.set(key, 1, ex=ttl, nx=True)
        return 1
    try:
        return int(value)
    except (ValueError, TypeError):
        await redis.set(key, 1, ex=ttl, nx=True)
        return 1


async def cache(key: str, request):
    redis = request.app.state.redis_client
    value = await redis.get(key)
    if value:
        return orjson.loads(value)
    return None


async def cached(key: str, data, request, ttl=60):
    redis = request.app.state.redis_client
    data = data.model_dump(exclude_none=True, exclude_defaults=True)
    payload = jsonable_encoder(data)
    await redis.set(key, orjson.dumps(payload), ex=ttl)


async def product_variant_invalidation(variant_id: int | str | list, request):
    redis = request.app.state.redis_client
    if isinstance(variant_id, (str, int)):
        variant_id = [variant_id]
    for v_id in variant_id:
        value = await redis.incr(f"variant_key:{v_id}")
        await redis.expire(f"variant_key:{v_id}", 7300)
    return value


async def product_variants_invalidation(product_id: str | int | list, request):
    redis = request.app.state.redis_client
    if isinstance(product_id, (str, int)):
        product_id = [product_id]
    for p_id in product_id:
        value = await redis.incr(f"product_variant_key:{p_id}")
        await redis.expire(f"product_variant_key:{p_id}", 7300)
    return value


async def order_global_invalidation(store_id: int, request):
    redis = request.app.state.redis_client
    value = await redis.incr(f"store_order_key:{store_id}")
    await redis.expire(f"store_order_key:{store_id}", 4000)
    return value


async def cart_invalidation(user_id: int, request):
    redis = request.app.state.redis_client
    cursor = 0
    pattern = f"carts:v*:{user_id}:*"
    delete = False
    while True:
        cursor, keys = await redis.scan(cursor=cursor, match=pattern, count=1000)
        if keys:
            await redis.unlink(*keys)
            delete = True
        if cursor == 0 or cursor == b"0" or cursor == "0":
            break
    return delete


async def product_version_invalidation(product_id: str | int | list, request):
    redis = request.app.state.redis_client
    if isinstance(product_id, (str, int)):
        product_id = [product_id]
    for p_id in product_id:
        value = await redis.incr(f"product_key:{p_id}")
        await redis.expire(f"product_key:{p_id}", 9000)
    return value


async def cart_global_invalidation(store_id: int, request):
    redis = request.app.state.redis_client
    value = await redis.incr(f"store_cart_key:{store_id}")
    await redis.expire(f"store_cart_key:{store_id}", 4000)
    return value


async def store_products_invalidation(store_id: int, request):
    redis = request.app.state.redis_client
    value = await redis.incr(f"store_product_key:{store_id}")
    await redis.expire(f"store_product_key:{store_id}", 9000)
    return value


async def member_global_invalidation(store_id: int, request):
    redis = request.app.state.redis_client
    value = await redis.incr(f"store_member_key:{store_id}")
    await redis.expire(f"store_member_key:{store_id}", 18100)
    return value
