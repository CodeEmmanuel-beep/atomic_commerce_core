from fastapi import (
    APIRouter,
    Depends,
    Query,
    UploadFile,
    File,
    BackgroundTasks,
    Form,
    Request,
)
from app.database.get import get_db
from sqlalchemy.ext.asyncio import AsyncSession
from app.api.v1.schemas import (
    PaginatedMetadata,
    ProductResponse,
    StandardResponse,
    ProductFilterEnum,
    ProductSearch,
    SingleProductResponse,
)
from app.services import product_service
from app.utils.s3_util import get_s3_client
from app.utils.redis import get_redis_client
from typing import Annotated
from typing import Any
from redis.asyncio import Redis

router = APIRouter(prefix="/product", tags=["Products"])

DatabaseDep = Annotated[AsyncSession, Depends(get_db)]

S3Dep = Annotated[Any, Depends(get_s3_client)]

RedDep = Annotated[Redis, Depends(get_redis_client)]


@router.post(
    "/add_product", response_model=StandardResponse, response_model_exclude_none=True
)
async def create_product(
    request: Request,
    db: DatabaseDep,
    s3_client: S3Dep,
    redis_client: RedDep,
    store_id: int = Form(...),
    sub_category_name: str = Form(...),
    primary_image: UploadFile = File(...),
    product_name: str = Form(...),
    product_description: str = Form(...),
):
    return await product_service.create(
        primary_image=primary_image,
        store_id=store_id,
        sub_category_name=sub_category_name,
        product_name=product_name,
        product_description=product_description,
        db=db,
        request=request,
        s3_Client=s3_client,
        redis_client=redis_client,
    )


@router.get(
    "/view_product_images/{product_id}",
    response_model=StandardResponse,
    response_model_exclude_none=True,
    response_model_exclude_defaults=True,
)
async def product_images_list(
    store_id: int,
    product_id: int,
    db: DatabaseDep,
    redis_client: RedDep,
    request: Request,
):
    return await product_service.view_product_pics(
        store_id=store_id,
        product_id=product_id,
        db=db,
        request=request,
        redis_client=redis_client,
    )


@router.put(
    "/edit_product", response_model=StandardResponse, response_model_exclude_none=True
)
async def product_change(
    request: Request,
    db: DatabaseDep,
    s3_client: S3Dep,
    redis_client: RedDep,
    store_id: int,
    product_id: int,
    background_task: BackgroundTasks,
    primary_image: UploadFile = File(None),
    product_name: str | None = Form(None),
    product_description: str | None = Form(None),
):
    return await product_service.product_change(
        store_id=store_id,
        product_id=product_id,
        primary_image=primary_image,
        product_name=product_name,
        product_description=product_description,
        db=db,
        request=request,
        s3_Client=s3_client,
        background_tasks=background_task,
        redis_client=redis_client,
    )


@router.get(
    "/store_product/{store_id}/{product_id}",
    response_model=StandardResponse[SingleProductResponse],
    response_model_exclude_none=True,
    response_model_exclude_defaults=True,
)
async def get_store_product(
    db: DatabaseDep,
    store_id: int,
    product_id: int,
    request: Request,
    redis_client: RedDep,
):
    return await product_service.store_product(
        store_id=store_id,
        db=db,
        product_id=product_id,
        request=request,
        redis_client=redis_client,
    )


@router.get(
    "/store_products_list/{store_id}",
    response_model=StandardResponse,
    response_model_exclude_none=True,
    response_model_exclude_defaults=True,
)
async def store_products(
    request: Request,
    db: DatabaseDep,
    redis_client: RedDep,
    store_id: int,
    cursor_id: int | None = Query(None, ge=1),
    limit: int = Query(10, ge=1, le=100),
):
    return await product_service.list_store_products(
        request=request,
        store_id=store_id,
        db=db,
        cursor_id=cursor_id,
        limit=limit,
        redis_client=redis_client,
    )


@router.get(
    "/search_products",
    response_model=StandardResponse[PaginatedMetadata[ProductResponse]],
    response_model_exclude_none=True,
    response_model_exclude_defaults=True,
)
async def search(
    request: Request,
    db: DatabaseDep,
    search_value: str,
    seed: float = 0.5,
    filters: ProductFilterEnum = Query(None),
    search: ProductSearch = Query(ProductSearch.product_name),
    page: int = Query(1, ge=1),
    limit: int = Query(10, ge=1, le=100),
):
    return await product_service.search_product(
        seed=seed,
        filters=filters.value if filters else None,
        search_value=search_value,
        search=search.value,
        page=page,
        limit=limit,
        db=db,
        request=request,
    )


@router.delete(
    "/delete/{store_id}/{product_id}",
    response_model=StandardResponse,
    response_model_exclude_none=True,
)
async def delete_product(
    request: Request,
    store_id: int,
    product_id: int,
    background_task: BackgroundTasks,
    db: DatabaseDep,
    s3_client: S3Dep,
    redis_client: RedDep,
):
    return await product_service.delete_one(
        store_id=store_id,
        redis_client=redis_client,
        product_id=product_id,
        background_task=background_task,
        db=db,
        request=request,
        s3_Client=s3_client,
    )
