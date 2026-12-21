from fastapi import FastAPI, HTTPException, Request, status, Response, Depends
import aioboto3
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
from sqlalchemy import text
from fastapi.exceptions import RequestValidationError
from app.utils.logger import get_logger
from contextlib import asynccontextmanager
import httpx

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
        session = aioboto3.Session()
        s3_ctx = session.client(
            "s3",
            aws_access_key_id=settings.AWS_ACCESS_KEY_ID,
            aws_secret_access_key=settings.AWS_SECRET_ACCESS_KEY,
            region_name=settings.AWS_REGION,
            config=s3_config,
        )
        app.state.s3_ctx = s3_ctx
        app.state.s3_client = await s3_ctx.__aenter__()
        app.state.httpx_client = httpx.AsyncClient(
            timeout=httpx.Timeout(5.0), limits=limits
        )
        yield
    finally:
        httpx_c = getattr(app.state, "httpx_client", None)
        if httpx_c is not None:
            await httpx_c.aclose()
        s3_ = getattr(app.state, "s3_ctx", None)
        if s3_ is not None:
            await s3_.__aexit__(None, None, None)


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


error_logger = get_logger("middleware_error_requests")
request_logger = get_logger("middleware_requests")


@app.middleware("http")
async def requests(request: Request, call_next):
    start = time.time()
    try:
        process = await call_next(request)
    except Exception as exc:
        duration = time.time() - start
        error_logger.error(
            f"{request.method}-{request.url.path}|error:{exc}|duration:{duration:.3f}s"
        )
        raise
    duration = time.time() - start
    request_logger.info(
        f"{request.method}-{request.url.path}|status:{process.status_code}|duration:{duration:.3f}s"
    )
    return process


@app.get("/healthcheck", include_in_schema=False, status_code=status.HTTP_200_OK)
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


@app.get("/", include_in_schema=False)
def home():
    return {
        "message": "Welcome to Emmanuel's E-Commerce Core API. Append /docs to the existing url address to explore the endpoints"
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
