from sqlalchemy import select
from fastapi import HTTPException, Request
import uuid
from sqlalchemy.orm import selectinload
from werkzeug.utils import secure_filename
from app.logs.logger import get_logger
from app.models import Inventory, ProductVariant
from app.utils.redis import cache
from app.database.config import settings
from io import BytesIO
from sqlalchemy.ext.asyncio import AsyncSession
import copy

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
