from fastapi import HTTPException, status, Response
import uuid
from werkzeug.utils import secure_filename
from app.utils.logger import get_logger
from app.api.v1.schemas import (
    PaginatedMetadata,
    ProductResponse,
    StandardResponse,
    PaginatedResponse,
    CursorPaginatedResponse,
    SingleProductResponse,
    ProductVariantResponse,
    ProductImageResponse,
)
from app.database.config import settings
from app.models import (
    Product,
    Category,
    Inventory,
    SubCategory,
    ProductVariant,
    VariantImage,
)
from sqlalchemy import select, func, cast, update, String, delete
from sqlalchemy.orm import selectinload, joinedload
from sqlalchemy.exc import IntegrityError
from datetime import datetime, timezone
from app.utils.redis import (
    cache_version,
    cached,
    cache,
    product_version_invalidation,
    product_variants_invalidation,
    product_variant_invalidation,
)
from app.atomic_commerce_platform.downstream_resource import store_permission
from app.utils.helper import upload_photo_helper
from app.utils.s3_util import clean_up
import re

logger = get_logger("products")


async def _cleanup(db, s3_client, filename):
    if filename:
        await clean_up(
            s3_client,
            filename,
            context_1="error removing orphaned product images",
            context_2="successfully removed orphaned product images",
        )


async def create(
    user_id,
    store_id,
    product_name,
    sub_category_name,
    product_description,
    primary_image,
    s3_Client,
    db,
    request,
):
    store = await store_permission(user_id, store_id, request)
    sub_categories = store.get("sub_category") or []
    allowed_sub_categories = {
        s.strip().lower() for s in sub_categories if isinstance(s, str)
    }
    if sub_category_name.strip().lower() not in allowed_sub_categories:
        logger.warning(
            "user: %s, entered an invalid sub_category: %s, expected: %s",
            user_id,
            sub_category_name,
            store.get("sub_category"),  # type: ignore
        )
        raise HTTPException(status_code=404, detail="sub_category not found")
    sub_category = (
        await db.execute(
            select(SubCategory.id).where(
                func.trim(SubCategory.name) == sub_category_name,  # type: ignore
                SubCategory.category_id == store.get("category_id"),  # type: ignore
            )
        )
    ).scalar_one_or_none()
    if not sub_category:
        logger.warning("user: %s, entered an invalid sub_category", user_id)
        raise HTTPException(status_code=404, detail="sub_category not found")
    filename = None
    try:
        filename = await upload_photo_helper(s3_Client, primary_image, user_id)
        primary_image = filename
        new_product = Product(
            store_id=store_id,
            product_name=product_name,
            primary_image=filename,
            created_by=user_id,
            product_description=product_description,
            category_id=store.get("category_id"),  # type: ignore
            sub_category_id=sub_category,
        )
        db.add(new_product)
        await db.commit()
    except HTTPException:
        await db.rollback()
        if filename:
            await _cleanup(db, s3_Client, filename)
        raise
    except IntegrityError as e:
        await db.rollback()
        if filename:
            await _cleanup(db, s3_Client, filename)
        logger.error("database error while saving product data:  %s", str(e))
        raise HTTPException(status_code=400, detail="database error")
    except Exception:
        await db.rollback()
        if filename:
            await _cleanup(db, s3_Client, filename)
        logger.exception("error while saving product data")
        raise HTTPException(status_code=500, detail="internal server error")
    logger.info("product created successfully by user %s", user_id)
    return StandardResponse(
        status="success", message="product added to shelve", data=None
    )


async def view_product_pics(product_id, db):
    cache_key = f"product_image:{product_id}"
    product_image_cache = await cache(cache_key)
    if product_image_cache:
        logger.info("Cache hit for product_images")
        return StandardResponse(**product_image_cache)
    stmt = (
        select(VariantImage)
        .join(ProductVariant, VariantImage.variant_id == ProductVariant.id)
        .join(Product, ProductVariant.product_id == Product.id)
        .join(Store, ProductVariant.store_id == Store.id)
        .where(
            ProductVariant.product_id == product_id,
            Product.is_deleted.is_(False),
            Store.is_deleted.is_(False),
            ProductVariant.is_deleted.is_(False),
            Store.approved.is_(True),
        )
    )
    p_image = (await db.execute(stmt)).scalars().all()
    if not p_image:
        raise HTTPException(status_code=404, detail="product images not found")
    data = [ProductImageResponse.model_validate(p) for p in p_image]
    response = StandardResponse(status="success", message="product_images", data=data)
    await cached(cache_key, response, ttl=600)
    return response


async def product_change(
    user_id,
    store_id,
    product_id,
    primary_image,
    product_name,
    product_description,
    db,
    request,
    s3_Client,
    background_tasks,
):
    await store_permission(user_id, store_id, request)
    filename = None
    old_photo = None
    has_changed = False
    if primary_image:
        filename = await upload_photo_helper(s3_Client, primary_image, user_id)
    try:
        stmt = (
            select(Product)
            .where(
                Product.store_id == store_id,
                Product.id == product_id,
                Product.is_deleted.is_(False),
            )
            .with_for_update()
        )
        product = (await db.execute(stmt)).scalar_one_or_none()
        if not product:
            logger.warning(
                "user: %s, tried editing a non existent product, product_id: %s",
                user_id,
                product_id,
            )
            raise HTTPException(status_code=404, detail="product not found")
        if filename:
            old_photo = product.primary_image
            product.primary_image = filename
            has_changed = True
        update_fields = {
            "product_name": product_name,
            "product_description": product_description,
        }
        for attr, field in update_fields.items():
            if field is not None:
                setattr(product, attr, field)
                has_changed = True
        if not has_changed:
            await db.rollback()
            return Response(status_code=status.HTTP_204_NO_CONTENT)
        product.updated_by = user_id
        await db.commit()
        if old_photo:
            await clean_up(
                s3_Client,
                old_photo,
                context_1="error removing orphaned product images",
                context_2="successfully removed orphaned product images",
            )
        logger.info("successfully updated product data")
    except HTTPException:
        await db.rollback()
        if filename:
            await _cleanup(db, s3_Client, filename)
        raise
    except IntegrityError:
        await db.rollback()
        if filename:
            await _cleanup(db, s3_Client, filename)
        logger.error("database error occurred while updating product data")
        raise HTTPException(status_code=400, detail="database error")
    except Exception:
        await db.rollback()
        if filename:
            await _cleanup(db, s3_Client, filename)
        logger.exception("error occurred while updating product data")
        raise HTTPException(status_code=500, detail="internal server error")
    background_tasks.add_task(product_version_invalidation, product_id)
    logger.info("user %s edited product %s successfully", user_id, product_id)
    return StandardResponse(
        status="success", message="product updated successfully", data=None
    )


async def store_product(
    db,
    store_id,
    product_id,
):
    version = await cache_version(f"product_key:{product_id}")
    cache_key = f"product:{version}:{store_id}:{product_id}"
    product_cache = await cache(cache_key)
    if product_cache:
        logger.info("Cache hit for product %s in store: %s", product_id, store_id)
        return StandardResponse(**product_cache)
    stmt = (
        select(Product)
        .join(Store, Product.store_id == Store.id)
        .options(
            selectinload(Product.store),
            selectinload(Product.productvariants).selectinload(
                ProductVariant.inventory
            ),
        )
        .where(
            Product.is_deleted.is_(False),
            Store.id == store_id,
            Store.approved.is_(True),
            Store.is_deleted.is_(False),
            Product.id == product_id,
        )
    )
    product = (await db.execute(stmt)).scalar_one_or_none()
    if not product:
        logger.warning("Product %s not found in store %s", product_id, store_id)
        raise HTTPException(status_code=404, detail="Product not found")
    productvariants = [v for v in product.productvariants if not v.is_deleted]
    data = SingleProductResponse.model_validate(product)
    if productvariants:
        data.productvariants = [
            ProductVariantResponse.model_validate(v) for v in productvariants
        ]
    full_response = StandardResponse(
        status="success", message="product data", data=data
    )
    await cached(cache_key, full_response, ttl=7200)
    logger.info(
        "product %s of store %s fetched successfully",
        product_id,
        store_id,
    )
    return full_response


async def list_store_products(
    db,
    store_id,
    cursor_id,
    limit,
):
    version = await cache_version(f"store_product_key:{store_id}")
    cache_key = f"store_product:{version}:{store_id}:{cursor_id}:{limit}"
    product_cache = await cache(cache_key)
    if product_cache:
        logger.info("Cache hit for products in store: %s", store_id)
        return StandardResponse(**product_cache)
    stmt = (
        select(Product)
        .join(Store, Product.store_id == Store.id)
        .options(joinedload(Product.store))
        .where(
            Product.is_deleted.is_(False),
            Store.id == store_id,
            Store.is_deleted.is_(False),
            Store.approved.is_(True),
        )
        .order_by(Product.id.asc())
    )
    if cursor_id is not None:
        stmt = stmt.where(Product.id > cursor_id)
    products = (await db.execute(stmt.limit(limit + 1))).unique().scalars().all()
    has_more = len(products) > limit
    if has_more:
        products = products[:limit]
    next_cursor = products[-1].id if products else None
    if products:
        store_data = StoreRes.model_validate(products[0].store)
    else:
        store_obj = await db.get(Store, store_id)
        if not store_obj or store_obj.is_deleted or not store_obj.approved:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Store not found"
            )
        store_data = StoreRes.model_validate(store_obj)
    data = PaginatedMetadata[ProductResponse](
        items=[ProductResponse.model_validate(product) for product in products],
        cursor_pagination=CursorPaginatedResponse(
            next_cursor=next_cursor, limit=limit, has_more=has_more
        ),
    )
    full_response = StandardResponse(
        status="success",
        message="products data",
        data={"store": store_data, "products": data},
    )
    await cached(cache_key, full_response, ttl=7200)
    logger.info(
        "products of store %s fetched successfully, cursor_id: %s, limit: %s",
        store_id,
        cursor_id,
        limit,
    )
    return full_response


async def search_product(seed, filters, search, search_value, page, limit, db):
    offset = (page - 1) * limit
    if not search_value:
        logger.warning("user tried to execute an empty request")
        raise HTTPException(status_code=400, detail="you can not search a blank field")
    clean_search = search_value.strip()
    sanitized = re.sub(r"[^\w\s]", "", clean_search)
    formatted_words = [words for words in sanitized.split() if words]
    if not formatted_words:
        raise HTTPException(
            status_code=400, detail="search query contains no valid search terms"
        )
    ts_query_str = " & ".join(f"{word}:*" for word in formatted_words)
    version = await cache_version("search_product_key")
    cache_key = f"platform_product:{version}:{filters}:{search}:{ts_query_str}:{clean_search}:{page}:{limit}"
    product_cache = await cache(cache_key)
    if product_cache:
        logger.info("Cache hit for searched products")
        return StandardResponse(**product_cache)
    order_map = {
        None: (func.md5(func.concat(cast(Product.id, String), str(seed))),),
        "quality": (Product.avg_rating.desc(), Product.review_count.desc()),
        "latest": (Product.created_at.desc(),),
    }
    if filters not in order_map:
        raise HTTPException(status_code=400, detail="invalid filter")
    order = order_map[filters]
    stmt = (
        select(
            Product,
        )
        .join(Store, Product.store_id == Store.id)
        .where(
            Store.approved.is_(True),
            Store.is_deleted.is_(False),
            Product.is_deleted.is_(False),
        )
    )
    ranking = None
    if search == "product_name":
        ts_query = func.to_tsquery("english", ts_query_str)
        logger.info("filtering products by product name %s", ts_query_str)
        ranking = func.ts_rank(Product.searchable_text, ts_query)
        stmt = stmt.add_columns(ranking).where(
            Product.searchable_text.op("@@")(ts_query)
        )
    elif search == "category":
        logger.info("filltering products by category %s", clean_search)
        stmt = stmt.join(Category, Product.category_id == Category.id).where(
            Category.name.ilike(f"%{clean_search}%")
        )
    elif search == "sub_category":
        logger.info("filltering products by sub_category %s", clean_search)
        stmt = stmt.join(SubCategory, Product.sub_category_id == SubCategory.id).where(
            SubCategory.name.ilike(f"%{clean_search}%")
        )
    total = (
        await db.execute(select(func.count()).select_from(stmt.subquery()))
    ).scalar() or 0
    logger.info("total products querried %s", total)
    stmt = stmt.options(selectinload(Product.store))
    if ranking is not None:
        ordering = (
            ranking.desc(),
            *order,
            Product.id.asc(),
        )
    else:
        ordering = (
            *order,
            Product.id.asc(),
        )
    result = (
        await db.execute(stmt.order_by(*ordering).offset(offset).limit(limit))
    ).all()
    data = PaginatedMetadata[ProductResponse](
        items=[ProductResponse.model_validate(res[0]) for res in result],
        pagination=PaginatedResponse(page=page, limit=limit, total=total),
    )
    full_response = StandardResponse(
        status="success", message="products data", data=data
    )
    await cached(cache_key, full_response, ttl=600)
    logger.info("global search for products returned data successfully")
    return full_response


async def delete_one(
    user_id, store_id, product_id, background_task, db, request, s3_Client
):
    await store_permission(user_id, store_id, request)
    try:
        stmt = (
            select(Product)
            .options(
                selectinload(Product.productvariants).selectinload(
                    ProductVariant.vimage
                ),
            )
            .where(
                Product.store_id == store_id,
                Product.id == product_id,
                Product.is_deleted.is_(False),
            )
            .with_for_update()
        )
        product = (await db.execute(stmt)).scalar_one_or_none()
        if not product:
            logger.warning(
                "user: %s, tried deleting a non existent product, product_id: %s",
                user_id,
                product_id,
            )
            raise HTTPException(status_code=404, detail="product not found")
        now = datetime.now(timezone.utc)
        product.is_deleted = True
        product.deleted_by = user_id
        product.deleted_at = now
        if product.productvariants:
            for variant in product.productvariants:
                files_to_delete = [v.image for v in variant.vimage if v and v.image]
        rows = await db.execute(
            update(ProductVariant)
            .where(
                ProductVariant.product_id == product_id,
                ProductVariant.is_deleted.is_(False),
            )
            .values(is_deleted=True, deleted_at=now, deleted_by=user_id)
            .returning(ProductVariant.id)
        )
        variant_ids = rows.scalars().all()
        if variant_ids:
            (
                await db.execute(
                    update(Inventory)
                    .where(
                        Inventory.variant_id.in_(variant_ids),
                        Inventory.is_deleted.is_(False),
                    )
                    .values(is_deleted=True, deleted_at=now, deleted_by=user_id)
                )
            )
            await db.execute(
                delete(VariantImage).where(VariantImage.variant_id.in_(variant_ids))
            )
        await db.commit()
        background_task.add_task(product_version_invalidation, product_id)
        background_task.add_task(product_variants_invalidation, product_id)
        if variant_ids:
            background_task.add_task(product_variant_invalidation, variant_ids)
        if files_to_delete:
            background_task.add_task(
                clean_up,
                s3_Client,
                files_to_delete,
                context_1="error removing orphaned product images",
                context_2="successfully removed orphaned product images",
            )
    except HTTPException:
        await db.rollback()
        raise
    except IntegrityError:
        await db.rollback()
        logger.exception(
            "database error occurred while deleting product with id %s",
            product_id,
        )
        raise HTTPException(status_code=400, detail="database error")
    except Exception:
        await db.rollback()
        logger.exception("error occurred while deleting product with id %s", product_id)
        raise HTTPException(status_code=500, detail="internal server error")
    logger.info("deleted product %s", product_id)
    return StandardResponse(
        status="success",
        message="deleted product",
        data={
            "id": product_id,
            "user_id": user_id,
            "deleted": True,
        },
    )
