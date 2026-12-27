from sqlalchemy import (
    Column,
    DateTime,
    String,
    Integer,
    Float,
    ForeignKey,
    Boolean,
    Numeric,
    UniqueConstraint,
    Table,
    Enum as SQLEnum,
    LargeBinary,
    CheckConstraint,
    Text,
    Index,
    Date,
    text,
)
import uuid6
from sqlalchemy.dialects.postgresql import JSONB, TSVECTOR, UUID, ENUM as PG_ENUM
from enum import Enum
import uuid
from sqlalchemy.orm import relationship, mapped_column, Mapped, declarative_base
from sqlalchemy.schema import Computed
from sqlalchemy import func
from decimal import Decimal
from datetime import datetime, date

Base = declarative_base()


class Product(Base):
    __tablename__ = "product"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    store_id: Mapped[int] = mapped_column(Integer)
    product_name: Mapped[str] = mapped_column(String)
    primary_image: Mapped[str] = mapped_column(String, nullable=False)
    avg_rating: Mapped[Decimal] = mapped_column(
        Numeric(precision=3, scale=2), default=0
    )
    review_count: Mapped[int] = mapped_column(Integer, default=0)
    product_description: Mapped[str] = mapped_column(Text)
    category_id: Mapped[int] = mapped_column(Integer, ForeignKey("category.id"))
    sub_category_id: Mapped[int] = mapped_column(Integer, ForeignKey("subcategory.id"))
    product_availability: Mapped[str] = mapped_column(String, default="out_of_stock")
    created_by: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    vendor_verified: Mapped[bool] = mapped_column(Boolean, default=False)
    searchable_text: Mapped[str] = mapped_column(
        TSVECTOR,
        Computed(
            "setweight(to_tsvector('english', coalesce(product_name, '')), 'A') || "
            "setweight(to_tsvector('english', coalesce(product_description, '')), 'B')",
            persisted=True,
        ),
    )
    updated_by: Mapped[int | None] = mapped_column(Integer, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
    is_deleted: Mapped[bool] = mapped_column(Boolean, default=False)
    deleted_by: Mapped[int | None] = mapped_column(Integer, nullable=True)
    deleted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        Index("idx_gin_searchable_text", "searchable_text", postgresql_using="gin"),
        Index(
            "idx_product_category_active",
            "category_id",
            "sub_category_id",
            postgresql_where=text("is_deleted IS False"),
        ),
        Index(
            "idx_product_vendor",
            "product_name",
            postgresql_where=text("vendor_verified IS False"),
        ),
    )
    productvariants = relationship("ProductVariant", back_populates="product")
    category = relationship("Category", back_populates="products")
    sub_category = relationship("SubCategory", back_populates="products")


class ProductVariant(Base):
    __tablename__ = "productvariant"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    product_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("product.id"), index=True
    )
    store_id: Mapped[int] = mapped_column(Integer)
    sku: Mapped[str] = mapped_column(String, index=True)
    price: Mapped[Decimal] = mapped_column(Numeric(precision=10, scale=2))
    attributes: Mapped[dict] = mapped_column(JSONB)
    created_by: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    updated_by: Mapped[int | None] = mapped_column(Integer, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
    deleted_by: Mapped[int | None] = mapped_column(Integer, nullable=True)
    deleted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    is_deleted: Mapped[bool] = mapped_column(Boolean, default=False)

    __table_args__ = (Index("idx_attributes", "attributes", postgresql_using="gin"),)
    product = relationship("Product", back_populates="productvariants")
    cartitems = relationship("CartItem", back_populates="variant")
    orderitems = relationship("OrderItem", back_populates="variant")
    inventory = relationship("Inventory", back_populates="variant", uselist=False)
    vimage = relationship("VariantImage", back_populates="variant")


class VariantImage(Base):
    __tablename__ = "variantimage"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    variant_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("productvariant.id"), index=True
    )
    image: Mapped[str] = mapped_column(String)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    variant = relationship("ProductVariant", back_populates="vimage")


class Inventory(Base):
    __tablename__ = "inventory"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    store_id: Mapped[int] = mapped_column(Integer)
    variant_id: Mapped[int] = mapped_column(Integer, ForeignKey("productvariant.id"))
    stock_quantity: Mapped[int] = mapped_column(Integer, default=0)
    is_deleted: Mapped[bool] = mapped_column(Boolean, default=False)
    deleted_by: Mapped[int | None] = mapped_column(Integer, nullable=True)
    deleted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    last_updated: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    __table_args__ = (CheckConstraint("stock_quantity >= 0", name="positive_quantity"),)
    variant = relationship("ProductVariant", back_populates="inventory")


class PaymentStatus(str, Enum):
    PENDING = "pending"
    SUCCESS = "success"
    FAILED = "failed"
    REFUNDED = "refunded"


class Payment(Base):
    __tablename__ = "payment"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    order_id: Mapped[int] = mapped_column(Integer, ForeignKey("order.id"), index=True)
    payment_method: Mapped[str] = mapped_column(String)
    currency: Mapped[str] = mapped_column(String)
    subtotal: Mapped[Decimal] = mapped_column(Numeric(precision=10, scale=2))
    total_amount: Mapped[Decimal] = mapped_column(Numeric(precision=10, scale=2))
    payment_status: Mapped[PaymentStatus] = mapped_column(
        PG_ENUM(PaymentStatus, name="paymentstatus", native_enum=True),
        default=PaymentStatus.PENDING,
        index=True,
    )
    last_event_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), index=True, nullable=True
    )
    checkout_url: Mapped[str] = mapped_column(String, unique=True)
    reference_id: Mapped[str] = mapped_column(String, unique=True)
    transaction_id: Mapped[str | None] = mapped_column(
        String, index=True, nullable=True
    )
    discount_amount: Mapped[Decimal] = mapped_column(
        Numeric(precision=10, scale=2), default=0
    )
    shipping_fee: Mapped[Decimal] = mapped_column(
        Numeric(precision=10, scale=2), default=0
    )
    tax_rate: Mapped[float] = mapped_column(Float, default=0)
    tax_amount: Mapped[Decimal] = mapped_column(
        Numeric(precision=12, scale=2), default=0
    )
    last_event_id: Mapped[str | None] = mapped_column(String, index=True, nullable=True)
    last_updated: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
    payment_date: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    __table_args__ = (UniqueConstraint("order_id", name="unique_order_payment"),)
    order = relationship("Order", back_populates="payment")
    refunds = relationship("Refund", back_populates="payment")


class Refund(Base):
    __tablename__ = "refund"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    payment_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("payment.id"), index=True
    )
    order_id: Mapped[int] = mapped_column(Integer, ForeignKey("order.id"), index=True)
    refund_id: Mapped[str] = mapped_column(String, unique=True)
    refund_reason: Mapped[str] = mapped_column(String)
    refund_amount: Mapped[Decimal] = mapped_column(
        Numeric(precision=10, scale=2), default=0
    )
    last_event_id: Mapped[str | None] = mapped_column(String, index=True, nullable=True)
    last_event_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), index=True, nullable=True
    )
    refund_date: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    order = relationship("Order", back_populates="refunds")
    payment = relationship("Payment", back_populates="refunds")


class MembershipType(str, Enum):
    Standard = "Standard"
    Regular = "Regular"
    Premium = "Premium"


class Membership(Base):
    __tablename__ = "membership"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(Integer)
    store_id: Mapped[int] = mapped_column(Integer, index=True)
    membership_type: Mapped[MembershipType] = mapped_column(
        SQLEnum(MembershipType), default=MembershipType.Regular, index=True
    )
    is_active: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    is_deleted: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    delete_date: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    reactivation_date: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    start_date: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    orders = relationship("Order", back_populates="membership")
    carts = relationship(
        "Cart", back_populates="membership", cascade="all, delete-orphan"
    )
    subscriptions = relationship("Subscription", back_populates="membership")


class SubscriptionPlan(str, Enum):
    Standard = "Standard"
    Premium = "Premium"
    Regular = "Regular"


class SubscriptionStatus(str, Enum):
    inactive = "inactive"
    active = "active"
    past_due = "past_due"
    cancelled = "cancelled"


class Subscription(Base):
    __tablename__ = "subscription"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    membership_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("membership.id"), index=True
    )
    plan_name: Mapped[SubscriptionPlan] = mapped_column(
        SQLEnum(SubscriptionPlan),
        default=SubscriptionPlan.Standard,
        index=True,
    )
    price_id: Mapped[str | None] = mapped_column(String, nullable=True)
    plan_price: Mapped[Decimal | None] = mapped_column(
        Numeric(precision=10, scale=2), nullable=True
    )
    status: Mapped[SubscriptionStatus] = mapped_column(
        SQLEnum(SubscriptionStatus), default=SubscriptionStatus.inactive, index=True
    )
    customer_id: Mapped[str | None] = mapped_column(String, nullable=True)
    reference_id: Mapped[str | None] = mapped_column(String, index=True, nullable=True)
    last_event_id: Mapped[str | None] = mapped_column(String, index=True, nullable=True)
    last_event_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), index=True, nullable=True
    )
    expire_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), index=True, nullable=True
    )
    time_of_subscription: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    __table_args__ = (UniqueConstraint("membership_id", name="subscribed_member"),)
    membership = relationship("Membership", back_populates="subscriptions")


class Category(Base):
    __tablename__ = "category"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String, unique=True)
    created_by: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    deleted_by: Mapped[int | None] = mapped_column(Integer, nullable=True)
    deleted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=True)
    is_deleted: Mapped[bool] = mapped_column(Boolean, default=False, index=True)

    __table_args__ = (
        Index(
            "idx_category_trgm",
            "name",
            postgresql_using="gin",
            postgresql_ops={"name": "gin_trgm_ops"},
            postgresql_where=text("is_deleted IS False"),
        ),
    )
    products = relationship("Product", back_populates="category")
    sub_categories = relationship("SubCategory", back_populates="category")


class SubCategory(Base):
    __tablename__ = "subcategory"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    category_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("category.id"), index=True
    )
    name: Mapped[str] = mapped_column(String, unique=True)
    created_by: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    deleted_by: Mapped[int | None] = mapped_column(Integer, nullable=True)
    deleted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=True)
    is_deleted: Mapped[bool] = mapped_column(Boolean, default=False, index=True)

    __table_args__ = (
        Index(
            "idx_subcategory_trgm",
            "name",
            postgresql_using="gin",
            postgresql_ops={"name": "gin_trgm_ops"},
            postgresql_where=text("is_deleted IS False"),
        ),
    )
    products = relationship("Product", back_populates="sub_category")
    category = relationship("Category", back_populates="sub_categories")


class CartItem(Base):
    __tablename__ = "cartitem"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    cart_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("cart.id", ondelete="CASCADE"), index=True
    )
    quantity: Mapped[float] = mapped_column(Float, default=1)
    variant_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("productvariant.id"), index=True
    )

    variant = relationship("ProductVariant", back_populates="cartitems")
    cart = relationship("Cart", back_populates="cartitems")


class Cart(Base):
    __tablename__ = "cart"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(Integer, index=True)
    store_id: Mapped[int] = mapped_column(Integer, index=True)
    member_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("membership.id", ondelete="CASCADE"), index=True
    )
    check_out: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    total_quantity: Mapped[float] = mapped_column(Float, default=0)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), index=True
    )

    cartitems = relationship(
        "CartItem", back_populates="cart", cascade="all, delete-orphan"
    )
    membership = relationship("Membership", back_populates="carts")


class OrderStatus(str, Enum):
    pending = "pending"
    processing = "processing"
    paid = "paid"
    shipped = "shipped"
    delivered = "delivered"
    cancelled = "cancelled"


class Order(Base):
    __tablename__ = "order"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    delivery_address_id: Mapped[int | None] = mapped_column(
        Integer,
        index=True,
        nullable=True,
    )
    user_id: Mapped[int] = mapped_column(Integer, index=True)
    store_id: Mapped[int] = mapped_column(Integer)
    member_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("membership.id"), index=True, nullable=True
    )
    total_quantity: Mapped[float] = mapped_column(Float, default=0)
    delivery_address: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    order_delete: Mapped[bool] = mapped_column(Boolean, default=False)
    status: Mapped[OrderStatus] = mapped_column(
        SQLEnum(OrderStatus),
        default=OrderStatus.pending,
        nullable=False,
        index=True,
    )
    subtotal: Mapped[Decimal] = mapped_column(Numeric(precision=12, scale=2), default=0)
    total_amount: Mapped[Decimal] = mapped_column(
        Numeric(precision=12, scale=2), default=0
    )
    tax_rate: Mapped[float] = mapped_column(Float, default=0)
    tax_amount: Mapped[Decimal] = mapped_column(
        Numeric(precision=12, scale=2), default=0
    )
    shipping_fee: Mapped[Decimal] = mapped_column(
        Numeric(precision=12, scale=2), default=0
    )
    discount_amount: Mapped[Decimal] = mapped_column(
        Numeric(precision=12, scale=2), default=0
    )
    reference_id: Mapped[str | None] = mapped_column(String, unique=True, nullable=True)
    re_order_time: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), index=True, nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), index=True, nullable=False
    )

    payment = relationship("Payment", back_populates="order", uselist=False)
    refunds = relationship("Refund", back_populates="order")
    orderitems = relationship("OrderItem", back_populates="order")
    membership = relationship("Membership", back_populates="orders")


class OrderItem(Base):
    __tablename__ = "orderitem"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    order_id: Mapped[int] = mapped_column(Integer, ForeignKey("order.id"), index=True)
    variant_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("productvariant.id"), index=True
    )
    quantity: Mapped[float] = mapped_column(Float, default=1)
    price: Mapped[Decimal] = mapped_column(Numeric(precision=12, scale=2))

    variant = relationship("ProductVariant", back_populates="orderitems")
    order = relationship("Order", back_populates="orderitems")
