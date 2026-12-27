from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    computed_field,
    model_validator,
    field_validator,
)
from typing import TypeVar, Generic, Any
from datetime import datetime
from decimal import Decimal
from enum import Enum
import uuid
from app.utils.s3_util import get_public_url

T = TypeVar("T")


class PaginatedResponse(BaseModel):
    page: int
    limit: int
    total: int


class CursorPaginatedResponse(BaseModel):
    next_cursor: int | uuid.UUID | None = None
    limit: int
    has_more: bool


class PaginatedMetadata(BaseModel, Generic[T]):
    items: list[T]
    pagination: PaginatedResponse | None = None
    cursor_pagination: CursorPaginatedResponse | None = None


class StandardResponse(BaseModel, Generic[T]):
    status: str
    message: str
    data: T | None = None


class MemberStatus(str, Enum):
    active_members = "active_members"
    inactive_members = "inactive_members"
    deleted_members = "deleted_members"


class ProductFilterEnum(str, Enum):
    latest = "latest"
    quality = "quality"


class RankingEnum(str, Enum):
    top_product = "top_product"
    least_product = "least_product"


class ProductSearch(str, Enum):
    product_name = "product_name"
    category = "category"
    sub_category = "sub_category"


class AddSwapEnum(str, Enum):
    add = "add"
    swap = "swap"


class ProductStatisticsEnum(str, Enum):
    product_ratings = "product_ratings"
    product_sales = "product_sales"


class TimeFrameEnum(str, Enum):
    one_week = "1 week"
    one_month = "1 month"
    three_months = "3 months"
    six_months = "6 months"
    one_year = "1 year"
    total = "total"


class SubscriptionTypeEnum(str, Enum):
    one_time = "one_time"
    subscription = "subscription"


class StockRangeEnum(str, Enum):
    thirty_below = "thirty_below"
    five_below = "five_below"
    twenty_below = "twenty_below"
    fifty_below = "fifty_below"
    out_of_stock = "out_of_stock"
    above_fifty = "above_fifty"
    ten_below = "ten_below"


class SubscriptionResponse(BaseModel):
    id: int
    membership_id: int
    plan_name: str
    price_id: str | None = None
    plan_price: Decimal | None = None
    status: str
    expire_at: datetime | None = None
    time_of_subscription: datetime

    model_config = ConfigDict(from_attributes=True)


class Orders(BaseModel):
    order_id: int
    product_id: int
    quantity: float
    price: float


class MemRes(BaseModel):
    membership_type: str

    model_config = ConfigDict(from_attributes=True)


class Cart_Order_Variant_Response(BaseModel):
    id: int
    attributes: dict | Any
    sku: str
    price: Decimal

    model_config = ConfigDict(from_attributes=True)


class OrderItemRes(BaseModel):
    variant: Cart_Order_Variant_Response
    quantity: float
    price: Decimal

    model_config = ConfigDict(from_attributes=True)


class OrderResponse(BaseModel):
    store_id: int
    id: int
    membership: MemRes | None = None
    tax_rate: float
    tax_amount: Decimal
    shipping_fee: Decimal
    discount_amount: Decimal
    total_quantity: float
    subtotal: Decimal
    total_amount: Decimal
    status: str
    delivery_address: list | None = None
    created_at: datetime | None = None

    model_config = ConfigDict(from_attributes=True)


class CategoryResponse(BaseModel):
    id: int
    name: str

    model_config = ConfigDict(from_attributes=True)


class SubCategoryResponse(BaseModel):
    id: int
    category_id: int
    name: str

    model_config = ConfigDict(from_attributes=True)


class InventoryObj(BaseModel):
    stock_quantity: int

    model_config = ConfigDict(from_attributes=True)


class ProductVariantRequest(BaseModel):
    id: int | None = None
    store_id: int
    product_id: int | None = None
    attributes: dict | Any | None = None
    sku: str | None = None
    price: Decimal | None = None


class ProductVariantResponse(BaseModel):
    id: int
    product_id: int
    primary_image: str | None = None
    attributes: dict | Any
    sku: str
    price: Decimal
    inventory: InventoryObj | None = None

    model_config = ConfigDict(from_attributes=True)


class ProductImageResponse(BaseModel):
    id: int
    image: str

    @model_validator(mode="before")
    @classmethod
    def render_urls(cls, value: Any) -> Any:
        file = "image"
        if isinstance(value, dict):
            v = value.get(file, None)
        else:
            v = getattr(value, file, None)
        try:
            rendered = get_public_url(v)
            if isinstance(value, dict):
                value[file] = rendered
            else:
                setattr(value, file, rendered)
        except Exception as e:
            raise ValueError(
                f"could not render image url for field '{file}' with value '{v}': {e}"
            )
        return value

    model_config = ConfigDict(from_attributes=True)


class VariantInventoryResponse(BaseModel):
    id: int
    sku: str

    model_config = ConfigDict(from_attributes=True)


class InventoryResponse(BaseModel):
    id: int
    variant: VariantInventoryResponse
    stock_quantity: int
    last_updated: datetime

    model_config = ConfigDict(from_attributes=True)


class ProductRes(BaseModel):
    id: int
    store_id: int
    product_name: str
    primary_image: str
    product_availability: str
    avg_rating: Decimal = Field(default=Decimal("0.00"))

    @field_validator("primary_image", mode="before")
    @classmethod
    def full_url(cls, value) -> str | None:
        if not value:
            return None
        if value.startswith(("http://", "https://")):
            return value
        return get_public_url(value)  # type: ignore

    model_config = ConfigDict(from_attributes=True)


class SingleProductResponse(BaseModel):
    id: int
    product_name: str
    primary_image: str
    avg_rating: Decimal = Field(default=Decimal("0.00"))
    review_count: int = Field(default=0)
    product_description: str
    product_availability: str
    productvariants: list | None = None

    @field_validator("primary_image", mode="before")
    @classmethod
    def full_url(cls, value) -> str | None:
        if not value:
            return None
        if value.startswith(("http://", "https://")):
            return value
        return get_public_url(value)  # type: ignore

    model_config = ConfigDict(from_attributes=True)


class ProductResponse(BaseModel):
    id: int
    product_name: str
    primary_image: str
    avg_rating: Decimal = Field(default=Decimal("0.00"))
    review_count: int = Field(default=0)
    product_description: str
    product_availability: str

    @field_validator("primary_image", mode="before")
    @classmethod
    def full_url(cls, value) -> str | None:
        if not value:
            return None
        if value.startswith(("http://", "https://")):
            return value
        return get_public_url(value)  # type: ignore

    model_config = ConfigDict(from_attributes=True)


class PaymentResponse(BaseModel):
    id: int
    order_id: int
    payment_method: str
    currency: str
    payment_status: str
    subtotal: Decimal
    shipping_fee: Decimal
    tax_amount: Decimal
    discount_amount: Decimal
    total_amount: Decimal
    total_refund: Decimal | None = Field(default_factory=Decimal)
    reference_id: str
    transaction_id: str | None = None
    payment_date: datetime | None = None

    model_config = ConfigDict(from_attributes=True)


class CartItemReponse(BaseModel):
    id: int
    variant: Cart_Order_Variant_Response
    quantity: int

    model_config = ConfigDict(from_attributes=True)


class CartResponse(BaseModel, Generic[T]):
    id: int
    store_id: int
    items: list[CartItemReponse] = Field(default_factory=list)
    total_quantity: float
    check_out: bool = Field(default=False)
    created_at: datetime | None = None

    model_config = ConfigDict(from_attributes=True)


class MembershipResponse(BaseModel):
    id: int
    membership_type: str
    is_active: bool = Field(default=False)
    start_date: datetime

    @computed_field
    def offer_status(self) -> str:
        if not self.is_active:
            return "must be an active member to receive a membership discount"
        discounts = {"Regular": "1%", "Standard": "2%", "Premium": "3%"}
        rate = discounts.get(self.membership_type, "0%")
        return f"{rate} discount on every purchase"

    model_config = ConfigDict(from_attributes=True)


class MembershipRes(BaseModel):
    id: int
    membership_type: str
    start_date: datetime
    pause_date: datetime | None = None
    reativation_data: datetime | None = None
    delete_date: datetime | None = None

    model_config = ConfigDict(from_attributes=True)
