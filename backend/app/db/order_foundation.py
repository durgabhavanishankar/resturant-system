"""Register Phase 6.1 models after the existing models have loaded."""

from enum import Enum

from sqlalchemy import text

from app.db.base import Base
from app.db.order_foundation_schema import define


class CustomerSessionStatus(str, Enum):
    active = "active"
    expired = "expired"
    closed = "closed"
    revoked = "revoked"


class CartStatus(str, Enum):
    active = "active"
    converted = "converted"
    abandoned = "abandoned"
    expired = "expired"


def register(order, order_item):
    tables, extensions, keys, constraints = define(Base.metadata)
    for model in (order, order_item):
        for column in extensions[model.__tablename__]:
            setattr(model, column.name, column)
    for mapping in (keys, constraints):
        for name, entries in mapping.items():
            for entry in entries:
                Base.metadata.tables[name].append_constraint(entry)
    for name, column in [("orders", "total_amount"), ("order_items", "unit_price")]:
        Base.metadata.tables[name].c[column].type.precision = 14
    names = (
        "CustomerSession",
        "Cart",
        "CartItem",
        "CartItemAddon",
        "OrderItemAddon",
        "OrderStatusHistory",
        "OrderCounter",
    )
    return tuple(
        type(name, (Base,), {"__table__": table, "__module__": __name__})
        for name, table in zip(names, tables, strict=True)
    )


async def allocate_order_number(session, restaurant_id):
    """Allocate within caller transaction; rollback also rolls back allocation."""
    result = await session.execute(
        text("""
        INSERT INTO order_counters (restaurant_id, business_date, last_number)
        SELECT id, (CURRENT_TIMESTAMP AT TIME ZONE timezone)::date, 1
        FROM restaurants WHERE id = :restaurant_id
        ON CONFLICT (restaurant_id, business_date) DO UPDATE
        SET last_number = order_counters.last_number + 1, updated_at = now()
        RETURNING business_date, last_number
    """),
        {"restaurant_id": restaurant_id},
    )
    day, number = result.one()
    return f"ORD-{day:%Y%m%d}-{number:06d}"
