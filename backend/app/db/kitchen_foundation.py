"""Register kitchen tables after existing order models."""

from sqlalchemy import UniqueConstraint

from app.db.base import Base
from app.db.kitchen_foundation_schema import define


def register():
    Base.metadata.tables["order_items"].append_constraint(
        UniqueConstraint(
            "restaurant_id", "order_id", "id", name="uq71_order_line_scope"
        )
    )
    names = (
        "KitchenStation",
        "KitchenStationAssignment",
        "KitchenTicket",
        "KitchenTicketItem",
        "KitchenTicketEvent",
        "KitchenSettings",
    )
    return tuple(
        type(name, (Base,), {"__table__": table, "__module__": __name__})
        for name, table in zip(names, define(Base.metadata), strict=True)
    )
