from fastapi import FastAPI, HTTPException, Request, status, Response, Depends
from aioboto3 import Session
from app.database.config import settings
from botocore.config import Config
import time
from fastapi.openapi.utils import get_openapi
from app.database.get import get_db
from sqlalchemy.ext.asyncio import AsyncSession
from app.api.v1.routes import (
    product,
    cart,
    category,
    order,
    membership,
    payment,
    inventory,
    sub_category,
    product_variant,
)
from app.exceptions import (
    make_exception_handler,
    make_http_exception_handler,
    make_validation_error_handler,
)
from fastapi.responses import JSONResponse
from sqlalchemy import text
from fastapi.exceptions import RequestValidationError
from app.utils.logger import structured_logger
from contextlib import asynccontextmanager, AsyncExitStack
import httpx
from jose import jwt, JWTError, ExpiredSignatureError
from app.database.config import settings
from redis import asyncio as aioredis
from redis.exceptions import (
    BusyLoadingError,
    ConnectionError as RedisConnectionError,
    TimeoutError as RedisTimeoutError,
)
from redis.backoff import ExponentialWithJitterBackoff
from redis.asyncio.retry import Retry

retry = Retry(
    backoff=ExponentialWithJitterBackoff(base=0.008, cap=0.512),
    retries=3,
    supported_errors=(RedisConnectionError, RedisTimeoutError, OSError),
)

s3_config = Config(
    region_name=settings.AWS_REGION,
    max_pool_connections=25,
    connect_timeout=5.0,
    read_timeout=30.0,
    retries={"max_attempts": 3, "mode": "standard"},
)

limits = httpx.Limits(
    max_connections=20,
    max_keepalive_connections=10,
    keepalive_expiry=30.0,
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    try:
        session = Session()
        async with AsyncExitStack() as stack:
            redis_client = await stack.enter_async_context(
                aioredis.from_url(
                    settings.REDIS_URL,
                    decode_responses=True,
                    socket_timeout=10,
                    retry=retry,
                    retry_on_error=[BusyLoadingError],
                )
            )
            app.state.redis_client = redis_client
            s3_client = await stack.enter_async_context(
                session.client(  # type: ignore
                    "s3",
                    aws_access_key_id=settings.AWS_ACCESS_KEY_ID,
                    aws_secret_access_key=settings.AWS_SECRET_ACCESS_KEY,
                    region_name=settings.AWS_REGION,
                    config=s3_config,
                )
            )
            app.state.s3_client = s3_client
            http_client = await stack.enter_async_context(
                httpx.AsyncClient(timeout=httpx.Timeout(5.0), limits=limits)
            )
            app.state.httpx_client = http_client
            yield
    finally:
        app.state.httpx_client = None
        app.state.s3_client = None
        app.state.redis_client = None


app = FastAPI(
    title="AtomicCommerce",
    docs_url="/core/docs",
    redoc_url="/core/redoc",
    openapi_url="/core/openapi.json",
    version="1.0",
    lifespan=lifespan,
)


def custom_openapi():
    if app.openapi_schema:
        return app.openapi_schema

    openapi_schema = get_openapi(
        title="AtomicCommerce Core Backend",
        version="1.0.0",
        description="API Documentation with JWT Bearer Authentication",
        routes=app.routes,
    )
    openapi_schema["components"]["securitySchemes"] = {
        "BearerAuth": {
            "type": "http",
            "scheme": "bearer",
            "bearerFormat": "JWT",
        }
    }
    openapi_schema["security"] = [{"BearerAuth": []}]

    app.openapi_schema = openapi_schema
    return app.openapi_schema


app.openapi = custom_openapi

logger = structured_logger("middleware_auth")
error_logger = structured_logger("middleware_error_requests")
request_logger = structured_logger("middleware_requests")

PUBLIC_PREFIX_PATHS = (
    "/core_commerce",
    "/product/view_product_images",
    "/product/store_product",
    "/product/search_products",
    "/product/store_products_list",
    "/product_variant/view_product_variant_images",
    "/core/docs",
    "/core/redoc",
    "/core/openapi.json",
)

PUBLIC_EXACT_PATHS = (
    "/category/get_category",
    "/sub_category/get_sub_category",
    "/payment/webhook",
    "/healthcheck",
    "/core",
)


@app.middleware("http")
async def auth_requests(request: Request, call_next):
    redis_client = request.app.state.redis_client
    normalized_path = (
        request.url.path if request.url.path == "/" else request.url.path.rstrip("/")
    )
    is_public = normalized_path in PUBLIC_EXACT_PATHS or normalized_path.startswith(
        PUBLIC_PREFIX_PATHS
    )
    if not is_public:
        client_ip = request.client.host if request.client else None
        auth_header = request.headers.get("Authorization")
        if not auth_header or not auth_header.startswith("Bearer "):
            logger.warning(
                "authentication_failed",
                extra={
                    "event": "authentication_failed",
                    "reason": "missing_authorization_header",
                    "method": request.method,
                    "path": normalized_path,
                    "client_ip": client_ip,
                },
            )
            return JSONResponse(status_code=401, content={"detail": "Missing token"})
        parts = auth_header.split()
        if parts[0].lower() != "bearer" or len(parts) != 2:
            logger.warning(
                "authentication_failed",
                extra={
                    "event": "authentication_failed",
                    "reason": "invalid_authorization_header",
                    "method": request.method,
                    "path": normalized_path,
                    "client_ip": client_ip,
                },
            )
            return JSONResponse(
                status_code=401, content={"detail": "Invalid auth header"}
            )
        token = parts[1]
        try:
            payload = jwt.decode(
                token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM]
            )
            user_id = payload.get("user_id")
            jti = payload.get("jti")
            if not user_id:
                logger.warning(
                    "authentication_failed",
                    extra={
                        "event": "authentication_failed",
                        "reason": "missing_user_id",
                        "method": request.method,
                        "path": normalized_path,
                    },
                )
                return JSONResponse(
                    status_code=401, content={"detail": "Not authenticated"}
                )
            if not jti:
                logger.warning(
                    "authentication_failed",
                    extra={
                        "event": "authentication_failed",
                        "reason": "missing_jti",
                        "user_id": user_id,
                        "method": request.method,
                        "path": normalized_path,
                    },
                )
                return JSONResponse(
                    status_code=401, content={"detail": "Invalid token payload."}
                )
            try:
                async with redis_client.pipeline(transaction=False) as pipe:
                    pipe.exists(f"banned_client:{user_id}")
                    pipe.exists(f"blacklist:{jti}")
                    is_banned, is_blacklist = await pipe.execute()
            except Exception:
                logger.exception(
                    "authentication_store_unavailable",
                    extra={
                        "event": "authentication_store_unavailable",
                        "user_id": user_id,
                        "method": request.method,
                        "path": normalized_path,
                    },
                )
                return JSONResponse(
                    status_code=500,
                    content={
                        "detail": "Authentication service temporarily unavailable"
                    },
                )
            if is_banned:
                logger.warning(
                    "authentication_failed",
                    extra={
                        "event": "authentication_failed",
                        "reason": "user_banned",
                        "user_id": user_id,
                        "method": request.method,
                        "path": normalized_path,
                    },
                )
                return JSONResponse(
                    status_code=403, content={"detail": "User is banned"}
                )
            if is_blacklist:
                logger.warning(
                    "authentication_failed",
                    extra={
                        "event": "authentication_failed",
                        "reason": "token_blacklisted",
                        "user_id": user_id,
                        "method": request.method,
                        "path": normalized_path,
                    },
                )
                return JSONResponse(
                    status_code=401, content={"detail": "User is logged out"}
                )
            request.state.user = payload
            logger.info(
                "authentication_succeeded",
                extra={
                    "event": "authentication_succeeded",
                    "user_id": user_id,
                    "method": request.method,
                    "path": normalized_path,
                },
            )
            return await call_next(request)
        except ExpiredSignatureError:
            logger.warning(
                "authentication_failed",
                extra={
                    "event": "authentication_failed",
                    "reason": "token_expired",
                    "method": request.method,
                    "path": normalized_path,
                },
            )
            return JSONResponse(status_code=401, content={"detail": "Token expired"})
        except JWTError:
            logger.warning(
                "authentication_failed",
                extra={
                    "event": "authentication_failed",
                    "reason": "invalid_token",
                    "method": request.method,
                    "path": normalized_path,
                },
            )
            return JSONResponse(status_code=401, content={"detail": "Invalid token"})
    return await call_next(request)


@app.middleware("http")
async def requests(request: Request, call_next):
    start = time.perf_counter()
    method = request.method
    path = request.url.path
    client_ip = request.client.host if request.client else None
    try:
        process = await call_next(request)
    except Exception:
        duration = time.perf_counter() - start
        error_logger.exception(
            "request_processing_failed",
            extra={
                "event": "request_processing_failed",
                "method": method,
                "path": path,
                "client_ip": client_ip,
                "duration_seconds": round(duration, 3),
            },
            exc_info=True,
        )
        raise
    duration = time.perf_counter() - start
    request_logger.info(
        "request_completed",
        extra={
            "event": "request_completed",
            "method": method,
            "path": path,
            "status_code": process.status_code,
            "duration_seconds": round(duration, 3),
            "client_ip": client_ip,
        },
    )
    return process


@app.get("/core/healthcheck", include_in_schema=False, status_code=status.HTTP_200_OK)
async def healthcheck(response: Response, db: AsyncSession = Depends(get_db)):
    try:
        await db.execute(text("SELECT 1"))
        return {
            "status": "healthy",
            "database": "connected",
            "service": "marketplace_api",
        }
    except Exception as e:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        return {"status": "unhealthy", "database": str(e)}


@app.get("/core", include_in_schema=False)
def home():
    return {
        "message": "Welcome to AtomicCommerce Core API. Append /docs to the existing url address to explore the endpoints"
    }


app.include_router(category.router)
app.include_router(sub_category.router)
app.include_router(product.router)
app.include_router(product_variant.router)
app.include_router(inventory.router)
app.include_router(cart.router)
app.include_router(order.router)
app.include_router(membership.router)
app.include_router(payment.router)
app.add_exception_handler(RequestValidationError, make_validation_error_handler())
app.add_exception_handler(HTTPException, make_http_exception_handler())
app.add_exception_handler(Exception, make_exception_handler())
