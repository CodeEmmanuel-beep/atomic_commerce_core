from sqlalchemy import select
from fastapi import HTTPException
import uuid
from sqlalchemy.orm import selectinload
from werkzeug.utils import secure_filename
from app.utils.logger import get_logger
from app.models import Inventory, ProductVariant
from app.utils.s3_util import clean_up
from app.database.config import settings
from fastapi import Request
import uuid
import copy
from app.atomic_commerce_platform.downstream_resource import store_permission
from botocore.exceptions import ClientError

logger = get_logger("helper")


def user_role(request: Request):
    user = getattr(request.state, "user", None)
    if not user:
        raise HTTPException(status_code=401, detail="not authenticated")
    return user["role"]


def jwt_exp(request: Request):
    user = getattr(request.state, "user", None)
    if not user:
        raise HTTPException(status_code=401, detail="not authenticated")
    return int(user["exp"])


def user_jti(request: Request):
    user = getattr(request.state, "user", None)
    if not user:
        raise HTTPException(status_code=401, detail="not authenticated")
    return user["jti"]


def unique_id(request: Request):
    user = getattr(request.state, "user", None)
    if not user:
        raise HTTPException(status_code=401, detail="not authenticated")
    return int(user["user_id"])


def unique_name(request: Request):
    user = getattr(request.state, "user", None)
    if not user:
        raise HTTPException(status_code=401, detail="not authenticated")
    return user["sub"]


def deep_merge(d1, d2) -> dict:
    result = copy.deepcopy(d1)
    for k, v in d2.items():
        if k in result and isinstance(result[k], dict) and isinstance(v, dict):
            result[k] = deep_merge(result[k], v)
        else:
            result[k] = v
    return result


def detect_image_mime(data: bytes) -> str | None:
    if len(data) < 12:
        return None

    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"

    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"

    if data[:6] in (b"GIF87a", b"GIF89a"):
        return "image/gif"

    if data.startswith(b"RIFF") and data[8:12] == b"WEBP":
        return "image/webp"

    return None


async def pre_file_generator(photo, user_id):
    max_file_size = 5 * 1024 * 1024
    total_size = 0
    while chunk := await photo.read(1024 * 1024):
        total_size += len(chunk)
        if total_size > max_file_size:
            logger.warning(
                "user: %s, tried uploading an image larger than the max size approved, image size attempted: %s",
                user_id,
                total_size,
            )
            raise HTTPException(
                status_code=400, detail="File size exceeds the limit of 5MB"
            )
        yield chunk


async def file_generator(photo, user_id):
    buffer = bytearray()
    async for chunk in pre_file_generator(photo, user_id):
        buffer.extend(chunk)
    return bytes(buffer)


async def upload_photo_helper(s3_client, photo, user_id):
    allowed_extensions = {
        "image/jpeg",
        "image/jpg",
        "image/png",
        "image/gif",
        "image/webp",
    }
    filename = uuid.uuid4().hex + "_" + secure_filename(photo.filename)
    file = await file_generator(photo, user_id)
    detected_mime = detect_image_mime(file)
    if detected_mime not in allowed_extensions:
        logger.warning(
            "user '%s', tried uploading an invalid file type: %s",
            user_id,
            photo.content_type,
        )
        raise HTTPException(status_code=400, detail="Invalid file type")
    try:
        upload = await s3_client.put_object(
            Bucket=settings.BUCKET,
            Key=filename,
            Body=file,
            ContentType=detected_mime,
        )
        if upload["ResponseMetadata"]["HTTPStatusCode"] != 200:
            logger.error(
                "user: %s, failed to upload image to s3 bucket: %s, error: %s",
                user_id,
                filename,
                upload,
            )
            raise HTTPException(status_code=500, detail="Failed to upload image to S3")
        logger.info(
            "user: %s, successfully uploaded image to s3 bucket: %s", user_id, filename
        )
        return filename
    except HTTPException:
        if filename:
            await clean_up(
                s3_client,
                filename,
                context_1="error removing orphaned image",
                context_2="successfully removed orphaned image",
            )
        raise
    except ClientError as e:
        logger.error(
            "user: %s, failed to upload image to s3 bucket: %s, error: %s",
            user_id,
            filename,
            e,
        )
        raise HTTPException(status_code=500, detail="Failed to upload image to S3")
    except Exception as e:
        logger.exception(
            "user: %s, CRITICAL STORAGE ERROR while uploading image to s3 bucket: %s, error: %s",
            user_id,
            filename,
            e,
        )
        if filename:
            await clean_up(
                s3_client,
                filename,
                context_1="error removing orphaned image",
                context_2="successfully removed orphaned image",
            )
        raise HTTPException(status_code=500, detail="CRITICAL STORAGE ERROR")


async def view_performance_helper(
    slug,
    context,
    db,
    request,
    context_1: str | None = None,
    context_2: str | None = None,
):
    user_id = unique_id(request)
    if not user_id:
        logger.warning(f"unauthorized attempt at the {context} endpoint")
        raise HTTPException(status_code=401, detail="unauthorized access")
    row = (
        await db.execute(
            select(
                Store,
                exists().where(
                    store_owners.c.users_id == user_id,
                    store_owners.c.stores_id == Store.id,
                ),
            ).where(
                Store.slug == slug,
                Store.approved.is_(True),
            )
        )
    ).fetchone()
    target_store, is_owner = row or (None, None)
    if not target_store or not is_owner:
        logger.warning(
            "user %s attempted to access %s for store %s without permission or store not found",
            user_id,
            context,
            slug,
        )
        raise HTTPException(status_code=403, detail="restricted access")
    if context_1 and context_2:
        cache_key = f"{slug}:{context}:{context_1}:{context_2}"
    elif context_1:
        cache_key = f"{slug}:{context}:{context_1}"
    else:
        cache_key = f"{context}:{slug}"
    cached_data = await cache(cache_key)
    if cached_data:
        logger.info(f"cache hit at the {context} endpoint for store: %s", slug)
        return cached_data
    return cache_key, target_store


def store_inventory(store_id, inventory_id: int | None = None):
    base_filter = [
        Inventory.store_id == store_id,
        Inventory.is_deleted.is_(False),
        ProductVariant.is_deleted.is_(False),
    ]
    if inventory_id:
        base_filter.append(Inventory.id == inventory_id)
        stmt = (
            select(Inventory)
            .join(ProductVariant, Inventory.variant_id == ProductVariant.id)
            .options(selectinload(Inventory.variant))
            .where(*base_filter)
        )
    else:
        stmt = (
            select(Inventory)
            .join(ProductVariant, Inventory.variant_id == ProductVariant.id)
            .options(selectinload(Inventory.variant))
            .where(*base_filter)
        )
    return stmt


def restore_inventory(order):
    for orderitems in order.orderitems:
        if orderitems.variant and orderitems.variant.inventory:
            stock = orderitems.variant.inventory
            stock.stock_quantity += orderitems.quantity
            if orderitems.variant.product.product_availability == "out_of_stock":
                orderitems.variant.product.product_availability = "available"
