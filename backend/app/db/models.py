import enum
import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Enum,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


def new_uuid():
    return uuid.uuid4()


class StaffRole(str, enum.Enum):
    owner = "owner"
    admin = "admin"
    manager = "manager"
    waiter = "waiter"
    kitchen = "kitchen"
    cashier = "cashier"
    staff = "staff"


STAFF_ROLE_VALUES = tuple(role.value for role in StaffRole)

STAFF_ROLE_CHECK_SQL = (
    "role IN (" + ", ".join(f"'{role}'" for role in STAFF_ROLE_VALUES) + ")"
)


class OrderStatus(str, enum.Enum):
    pending = "pending"
    accepted = "accepted"
    preparing = "preparing"
    ready = "ready"
    served = "served"
    cancelled = "cancelled"


class PaymentStatus(str, enum.Enum):
    pending = "pending"
    paid = "paid"
    failed = "failed"
    refunded = "refunded"


class Restaurant(Base):
    __tablename__ = "restaurants"

    __table_args__ = (
        CheckConstraint(
            "char_length(btrim(name)) BETWEEN 2 AND 200",
            name="ck_restaurant_name_length",
        ),
        CheckConstraint(
            "slug ~ '^[a-z0-9]+(-[a-z0-9]+)*$'",
            name="ck_restaurant_slug_format",
        ),
        CheckConstraint(
            "country ~ '^[A-Z]{2}$'",
            name="ck_restaurant_country_format",
        ),
        CheckConstraint(
            "currency ~ '^[A-Z]{3}$'",
            name="ck_restaurant_currency_format",
        ),
        CheckConstraint(
            "tax_rate >= 0 AND tax_rate <= 100",
            name="ck_restaurant_tax_rate",
        ),
        CheckConstraint(
            "char_length(btrim(timezone)) > 0",
            name="ck_restaurant_timezone_not_empty",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=new_uuid,
    )

    name: Mapped[str] = mapped_column(String(200))

    slug: Mapped[str] = mapped_column(
        String(120),
        unique=True,
    )

    description: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    email: Mapped[str | None] = mapped_column(
        String(255),
        nullable=True,
    )

    phone: Mapped[str | None] = mapped_column(
        String(30),
        nullable=True,
    )

    address_line_1: Mapped[str | None] = mapped_column(
        String(255),
        nullable=True,
    )

    address_line_2: Mapped[str | None] = mapped_column(
        String(255),
        nullable=True,
    )

    city: Mapped[str | None] = mapped_column(
        String(100),
        nullable=True,
    )

    state: Mapped[str | None] = mapped_column(
        String(100),
        nullable=True,
    )

    postal_code: Mapped[str | None] = mapped_column(
        String(20),
        nullable=True,
    )

    country: Mapped[str] = mapped_column(
        String(2),
        default="IN",
        server_default="IN",
    )

    currency: Mapped[str] = mapped_column(
        String(3),
        default="INR",
    )

    timezone: Mapped[str] = mapped_column(
        String(100),
        default="Asia/Kolkata",
        server_default="Asia/Kolkata",
    )

    gstin: Mapped[str | None] = mapped_column(
        String(15),
        nullable=True,
    )

    tax_enabled: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        server_default=text("false"),
    )

    tax_rate: Mapped[Decimal] = mapped_column(
        Numeric(5, 2),
        default=Decimal("0.00"),
        server_default=text("0.00"),
    )

    logo_url: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    operating_hours: Mapped[dict | None] = mapped_column(
        JSONB(none_as_null=True),
        nullable=True,
    )

    is_active: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        server_default=text("true"),
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
    )


class StaffMember(Base):
    __tablename__ = "staff_members"

    __table_args__ = (
        UniqueConstraint(
            "restaurant_id",
            "user_id",
            name="uq_restaurant_staff",
        ),
        CheckConstraint(
            STAFF_ROLE_CHECK_SQL,
            name="ck_staff_member_role",
        ),
        CheckConstraint(
            "char_length(btrim(full_name)) BETWEEN 1 AND 150",
            name="ck_staff_member_full_name",
        ),
        Index(
            "ix_staff_members_user_active",
            "user_id",
            "is_active",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=new_uuid,
    )

    restaurant_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("restaurants.id"),
        index=True,
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        index=True,
    )

    role: Mapped[str] = mapped_column(String(30))

    full_name: Mapped[str] = mapped_column(String(150))

    is_active: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        server_default=text("true"),
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
    )


class RestaurantTable(Base):
    __tablename__ = "restaurant_tables"

    __table_args__ = (
        UniqueConstraint(
            "restaurant_id",
            "table_number",
            name="uq_restaurant_table_number",
        ),
        UniqueConstraint("qr_token"),
        CheckConstraint("table_number BETWEEN 1 AND 999999", name="ck_table_number"),
        CheckConstraint("capacity BETWEEN 1 AND 100", name="ck_table_capacity"),
        CheckConstraint("qr_version >= 1", name="ck_table_qr_version"),
        CheckConstraint(
            "table_name IS NULL OR length(btrim(table_name)) BETWEEN 1 AND 100",
            name="ck_table_name",
        ),
        CheckConstraint(
            "section IS NULL OR length(btrim(section)) BETWEEN 1 AND 100",
            name="ck_table_section",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=new_uuid,
    )

    restaurant_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("restaurants.id"),
        index=True,
    )

    table_number: Mapped[int] = mapped_column(Integer)

    capacity: Mapped[int] = mapped_column(Integer, default=4)

    qr_token: Mapped[str] = mapped_column(String(128))
    table_name: Mapped[str | None] = mapped_column(String(100), nullable=True)
    section: Mapped[str | None] = mapped_column(String(100), nullable=True)
    qr_version: Mapped[int] = mapped_column(
        Integer, default=1, server_default=text("1")
    )
    qr_rotated_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean, default=True, server_default=text("true")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class MenuCategory(Base):
    __tablename__ = "menu_categories"
    __table_args__ = (
        UniqueConstraint("restaurant_id", "id", name="uq_categories_tenant_id"),
        UniqueConstraint("restaurant_id", "name", name="uq_categories_name"),
        CheckConstraint(
            "length(btrim(name)) BETWEEN 1 AND 120", name="ck_categories_name"
        ),
        CheckConstraint("sort_order BETWEEN 0 AND 999999", name="ck_categories_sort"),
        Index("ix_categories_menu_order", "restaurant_id", "sort_order"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=new_uuid
    )
    restaurant_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("restaurants.id"), index=True
    )
    name: Mapped[str] = mapped_column(String(120))
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    sort_order: Mapped[int] = mapped_column(
        Integer, default=0, server_default=text("0")
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean, default=True, server_default=text("true")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class MenuItem(Base):
    __tablename__ = "menu_items"
    __table_args__ = (
        UniqueConstraint("restaurant_id", "id", name="uq_items_tenant_id"),
        UniqueConstraint("restaurant_id", "category_id", "name", name="uq_items_name"),
        CheckConstraint("length(btrim(name)) BETWEEN 1 AND 200", name="ck_items_name"),
        CheckConstraint("sort_order BETWEEN 0 AND 999999", name="ck_items_sort"),
        CheckConstraint("price >= 0 AND price <= 9999999999.99", name="ck_items_price"),
        CheckConstraint(
            "dietary_type IN ('unspecified','vegetarian','non_vegetarian','vegan','eggetarian')",
            name="ck_items_dietary",
        ),
        ForeignKeyConstraint(
            ["restaurant_id", "category_id"],
            ["menu_categories.restaurant_id", "menu_categories.id"],
            name="fk_items_tenant_parent",
        ),
        Index("ix_items_menu_order", "restaurant_id", "category_id", "sort_order"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=new_uuid
    )
    restaurant_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("restaurants.id"), index=True
    )
    category_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    name: Mapped[str] = mapped_column(String(200))
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    price: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    is_available: Mapped[bool] = mapped_column(Boolean, default=True)
    dietary_type: Mapped[str] = mapped_column(
        String(20), default="unspecified", server_default="unspecified"
    )
    allergen_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    sort_order: Mapped[int] = mapped_column(
        Integer, default=0, server_default=text("0")
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean, default=True, server_default=text("true")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class MenuItemVariant(Base):
    __tablename__ = "menu_item_variants"
    __table_args__ = (
        UniqueConstraint("restaurant_id", "id", name="uq_item_variants_tenant_id"),
        UniqueConstraint(
            "restaurant_id", "menu_item_id", "name", name="uq_item_variants_name"
        ),
        CheckConstraint(
            "length(btrim(name)) BETWEEN 1 AND 120", name="ck_item_variants_name"
        ),
        CheckConstraint(
            "sort_order BETWEEN 0 AND 999999", name="ck_item_variants_sort"
        ),
        CheckConstraint(
            "price >= 0 AND price <= 9999999999.99", name="ck_item_variants_price"
        ),
        ForeignKeyConstraint(
            ["restaurant_id", "menu_item_id"],
            ["menu_items.restaurant_id", "menu_items.id"],
            name="fk_item_variants_tenant_parent",
        ),
        Index(
            "ix_item_variants_menu_order", "restaurant_id", "menu_item_id", "sort_order"
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=new_uuid
    )
    restaurant_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("restaurants.id"), index=True
    )
    menu_item_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    name: Mapped[str] = mapped_column(String(120))
    price: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    is_available: Mapped[bool] = mapped_column(
        Boolean, default=True, server_default=text("true")
    )
    sort_order: Mapped[int] = mapped_column(
        Integer, default=0, server_default=text("0")
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean, default=True, server_default=text("true")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class MenuAddonGroup(Base):
    __tablename__ = "menu_addon_groups"
    __table_args__ = (
        UniqueConstraint("restaurant_id", "id", name="uq_addon_groups_tenant_id"),
        UniqueConstraint(
            "restaurant_id", "menu_item_id", "name", name="uq_addon_groups_name"
        ),
        CheckConstraint(
            "length(btrim(name)) BETWEEN 1 AND 120", name="ck_addon_groups_name"
        ),
        CheckConstraint("sort_order BETWEEN 0 AND 999999", name="ck_addon_groups_sort"),
        CheckConstraint(
            "min_selections >= 0 AND max_selections BETWEEN 1 AND 100 AND min_selections <= max_selections",
            name="ck_addon_groups_selection",
        ),
        ForeignKeyConstraint(
            ["restaurant_id", "menu_item_id"],
            ["menu_items.restaurant_id", "menu_items.id"],
            name="fk_addon_groups_tenant_parent",
        ),
        Index(
            "ix_addon_groups_menu_order", "restaurant_id", "menu_item_id", "sort_order"
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=new_uuid
    )
    restaurant_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("restaurants.id"), index=True
    )
    menu_item_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    name: Mapped[str] = mapped_column(String(120))
    min_selections: Mapped[int] = mapped_column(
        Integer, default=0, server_default=text("0")
    )
    max_selections: Mapped[int] = mapped_column(
        Integer, default=1, server_default=text("1")
    )
    sort_order: Mapped[int] = mapped_column(
        Integer, default=0, server_default=text("0")
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean, default=True, server_default=text("true")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class MenuAddonOption(Base):
    __tablename__ = "menu_addon_options"
    __table_args__ = (
        UniqueConstraint("restaurant_id", "id", name="uq_addon_options_tenant_id"),
        UniqueConstraint(
            "restaurant_id", "group_id", "name", name="uq_addon_options_name"
        ),
        CheckConstraint(
            "length(btrim(name)) BETWEEN 1 AND 120", name="ck_addon_options_name"
        ),
        CheckConstraint(
            "sort_order BETWEEN 0 AND 999999", name="ck_addon_options_sort"
        ),
        CheckConstraint(
            "price >= 0 AND price <= 9999999999.99", name="ck_addon_options_price"
        ),
        ForeignKeyConstraint(
            ["restaurant_id", "group_id"],
            ["menu_addon_groups.restaurant_id", "menu_addon_groups.id"],
            name="fk_addon_options_tenant_parent",
        ),
        Index("ix_addon_options_menu_order", "restaurant_id", "group_id", "sort_order"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=new_uuid
    )
    restaurant_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("restaurants.id"), index=True
    )
    group_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    name: Mapped[str] = mapped_column(String(120))
    price: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), default=Decimal("0.00"), server_default=text("0.00")
    )
    is_available: Mapped[bool] = mapped_column(
        Boolean, default=True, server_default=text("true")
    )
    sort_order: Mapped[int] = mapped_column(
        Integer, default=0, server_default=text("0")
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean, default=True, server_default=text("true")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class MenuItemImage(Base):
    __tablename__ = "menu_item_images"
    __table_args__ = (
        UniqueConstraint("restaurant_id", "id", name="uq_item_images_tenant_id"),
        UniqueConstraint("restaurant_id", "storage_path", name="uq_item_images_path"),
        CheckConstraint("sort_order BETWEEN 0 AND 999999", name="ck_item_images_sort"),
        CheckConstraint(
            "length(btrim(storage_path)) BETWEEN 1 AND 500", name="ck_item_images_path"
        ),
        ForeignKeyConstraint(
            ["restaurant_id", "menu_item_id"],
            ["menu_items.restaurant_id", "menu_items.id"],
            name="fk_item_images_tenant_parent",
        ),
        Index(
            "ix_item_images_menu_order", "restaurant_id", "menu_item_id", "sort_order"
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=new_uuid
    )
    restaurant_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("restaurants.id"), index=True
    )
    menu_item_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    storage_path: Mapped[str] = mapped_column(String(500))
    alt_text: Mapped[str | None] = mapped_column(String(200), nullable=True)
    sort_order: Mapped[int] = mapped_column(
        Integer, default=0, server_default=text("0")
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean, default=True, server_default=text("true")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class TableSession(Base):
    __tablename__ = "table_sessions"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=new_uuid,
    )

    restaurant_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("restaurants.id"),
        index=True,
    )

    table_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("restaurant_tables.id"),
        index=True,
    )

    status: Mapped[str] = mapped_column(
        String(20),
        default="open",
    )

    opened_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )


class Order(Base):
    __tablename__ = "orders"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=new_uuid,
    )

    restaurant_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("restaurants.id"),
        index=True,
    )

    session_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("table_sessions.id"),
        index=True,
    )

    status: Mapped[OrderStatus] = mapped_column(
        Enum(OrderStatus),
        default=OrderStatus.pending,
    )

    total_amount: Mapped[Decimal] = mapped_column(
        Numeric(12, 2),
        default=0,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )


class OrderItem(Base):
    __tablename__ = "order_items"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=new_uuid,
    )

    order_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("orders.id"),
        index=True,
    )

    menu_item_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("menu_items.id"),
    )

    item_name: Mapped[str] = mapped_column(String(200))

    quantity: Mapped[int] = mapped_column(Integer)

    unit_price: Mapped[Decimal] = mapped_column(
        Numeric(12, 2),
    )

    instructions: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )


class Payment(Base):
    __tablename__ = "payments"

    __table_args__ = (
        UniqueConstraint(
            "gateway_payment_id",
            name="uq_gateway_payment",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=new_uuid,
    )

    session_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("table_sessions.id"),
        index=True,
    )

    amount: Mapped[Decimal] = mapped_column(
        Numeric(12, 2),
    )

    status: Mapped[PaymentStatus] = mapped_column(
        Enum(PaymentStatus),
        default=PaymentStatus.pending,
    )

    method: Mapped[str] = mapped_column(String(30))

    gateway_payment_id: Mapped[str | None] = mapped_column(
        String(150),
        nullable=True,
    )


class Invoice(Base):
    __tablename__ = "invoices"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=new_uuid,
    )

    session_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("table_sessions.id"),
        index=True,
    )

    invoice_number: Mapped[str] = mapped_column(
        String(80),
        unique=True,
    )

    total_amount: Mapped[Decimal] = mapped_column(
        Numeric(12, 2),
    )

    issued_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )


class StaffInvitation(Base):
    __tablename__ = "staff_invitations"
    __table_args__ = (
        CheckConstraint(
            "role IN ('admin','manager','waiter','kitchen','cashier','staff')",
            name="ck_staff_invitation_role",
        ),
        CheckConstraint(
            "status IN ('pending','accepted','revoked','expired')",
            name="ck_staff_invitation_status",
        ),
        CheckConstraint(
            "token_hash ~ '^[0-9a-f]{64}$'", name="ck_staff_invitation_hash"
        ),
        CheckConstraint("expires_at > created_at", name="ck_staff_invitation_expiry"),
        CheckConstraint(
            "(status = 'accepted' AND accepted_by IS NOT NULL AND accepted_at IS NOT NULL AND revoked_at IS NULL) OR (status = 'revoked' AND revoked_at IS NOT NULL AND accepted_by IS NULL AND accepted_at IS NULL) OR (status IN ('pending','expired') AND accepted_by IS NULL AND accepted_at IS NULL AND revoked_at IS NULL)",
            name="ck_staff_invitation_lifecycle",
        ),
        Index(
            "uq_staff_invitation_pending_email",
            "restaurant_id",
            "email",
            unique=True,
            postgresql_where=text("status = 'pending'"),
        ),
    )
    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=new_uuid
    )
    restaurant_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("restaurants.id"), index=True
    )
    email: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(30))
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    status: Mapped[str] = mapped_column(
        String(20), default="pending", server_default="pending"
    )
    invited_by: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    accepted_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    accepted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class StaffAuditEvent(Base):
    __tablename__ = "staff_audit_events"
    __table_args__ = (
        CheckConstraint(
            "action IN ('invited','invitation_revoked','invitation_rotated','invitation_accepted','profile_updated','role_updated','status_updated')",
            name="ck_staff_audit_action",
        ),
        CheckConstraint(
            "target_membership_id IS NOT NULL OR invitation_id IS NOT NULL",
            name="ck_staff_audit_target",
        ),
        Index("ix_staff_audit_restaurant_created", "restaurant_id", "created_at"),
    )
    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=new_uuid
    )
    restaurant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("restaurants.id"))
    actor_user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    target_membership_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    invitation_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    action: Mapped[str] = mapped_column(String(50))
    previous_values: Mapped[dict | None] = mapped_column(JSONB(none_as_null=True))
    new_values: Mapped[dict | None] = mapped_column(JSONB(none_as_null=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


# Phase 6.1 registration
from app.db.order_foundation import register as _register_order_foundation  # noqa: E402

(
    CustomerSession,
    Cart,
    CartItem,
    CartItemAddon,
    OrderItemAddon,
    OrderStatusHistory,
    OrderCounter,
) = _register_order_foundation(Order, OrderItem)


# Phase 7.1 registration
from app.db.kitchen_foundation import register as _register_kitchen_foundation  # noqa: E402

(
    KitchenStation,
    KitchenStationAssignment,
    KitchenTicket,
    KitchenTicketItem,
    KitchenTicketEvent,
    KitchenSettings,
) = _register_kitchen_foundation()

from app.db.billing_schema import define as _define_billing  # noqa: E402

BillingSettings, BillingSequence, Bill, BillOrder, BillEvent = (
    type(name, (Base,), {"__table__": table, "__module__": __name__})
    for name, table in zip(
        ("BillingSettings", "BillingSequence", "Bill", "BillOrder", "BillEvent"),
        _define_billing(Base.metadata),
        strict=True,
    )
)


from app.db.payment_schema import define as _define_payment  # noqa: E402

PaymentTransaction = type(
    "PaymentTransaction",
    (Base,),
    {"__table__": _define_payment(Base.metadata), "__module__": __name__},
)


from app.db.refund_schema import define as _define_refund  # noqa: E402

PaymentRefund = type(
    "PaymentRefund",
    (Base,),
    {"__table__": _define_refund(Base.metadata), "__module__": __name__},
)
