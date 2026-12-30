"""Kitchen foundation schema, shared by ORM registration and frozen migration."""

import uuid

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB


def define(metadata):
    def uid(name, nullable=False):
        return sa.Column(name, sa.Uuid(), nullable=nullable)

    def pk():
        return sa.Column("id", sa.Uuid(), primary_key=True, default=uuid.uuid4)

    def tenant():
        return sa.Column(
            "restaurant_id", sa.Uuid(), sa.ForeignKey("restaurants.id"), nullable=False
        )

    def fk(name, cols, target, refs):
        return sa.ForeignKeyConstraint(
            cols, [f"{target}.{c}" for c in refs], name="fk71_" + name
        )

    def parent(name, col, target):
        return fk(name, ["restaurant_id", col], target, ["restaurant_id", "id"])

    def uq(name, *cols):
        return sa.UniqueConstraint(*cols, name="uq71_" + name)

    def ck(name, sql):
        return sa.CheckConstraint(sql, name="ck71_" + name)

    def stamp(name, nullable=False):
        return sa.Column(
            name,
            sa.DateTime(timezone=True),
            nullable=nullable,
            server_default=None if nullable else sa.func.now(),
        )

    def status():
        return sa.Column(
            "status", sa.String(20), nullable=False, server_default="pending"
        )

    def lifecycle(prefix):
        return ck(
            prefix + "_status", "status IN ('pending','preparing','ready','cancelled')"
        )

    def table(name, *cols):
        return sa.Table(name, metadata, *cols)

    stations = table(
        "kitchen_stations",
        pk(),
        tenant(),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("is_active", sa.Boolean, nullable=False, server_default=sa.true()),
        stamp("created_at"),
        stamp("updated_at"),
        uq("station_scope", "restaurant_id", "id"),
        uq("station_name", "restaurant_id", "name"),
        ck("station_name", "length(btrim(name)) BETWEEN 1 AND 100"),
    )
    assignments = table(
        "kitchen_station_assignments",
        pk(),
        tenant(),
        uid("station_id"),
        uid("menu_item_id", True),
        uid("category_id", True),
        parent("assignment_station", "station_id", stations.name),
        parent("assignment_item", "menu_item_id", "menu_items"),
        parent("assignment_category", "category_id", "menu_categories"),
        ck("assignment_target", "(menu_item_id IS NULL) <> (category_id IS NULL)"),
        uq("assignment_item", "restaurant_id", "menu_item_id"),
        uq("assignment_category", "restaurant_id", "category_id"),
        stamp("created_at"),
    )
    tickets = table(
        "kitchen_tickets",
        pk(),
        tenant(),
        uid("order_id"),
        uid("station_id"),
        status(),
        sa.Column("priority", sa.Integer, nullable=False, server_default="0"),
        stamp("created_at"),
        stamp("updated_at"),
        parent("ticket_order", "order_id", "orders"),
        parent("ticket_station", "station_id", stations.name),
        uq("ticket_order_station", "restaurant_id", "order_id", "station_id"),
        uq("ticket_scope", "restaurant_id", "order_id", "id"),
        lifecycle("ticket"),
        ck("ticket_priority", "priority BETWEEN 0 AND 100"),
    )
    items = table(
        "kitchen_ticket_items",
        pk(),
        tenant(),
        uid("order_id"),
        uid("ticket_id"),
        uid("order_item_id"),
        status(),
        stamp("created_at"),
        stamp("updated_at"),
        stamp("started_at", True),
        stamp("ready_at", True),
        fk(
            "item_ticket",
            ["restaurant_id", "order_id", "ticket_id"],
            tickets.name,
            ["restaurant_id", "order_id", "id"],
        ),
        fk(
            "item_order_line",
            ["restaurant_id", "order_id", "order_item_id"],
            "order_items",
            ["restaurant_id", "order_id", "id"],
        ),
        uq("item_once", "restaurant_id", "order_item_id"),
        lifecycle("item"),
        ck(
            "item_times",
            "(started_at IS NULL OR started_at >= created_at) AND (ready_at IS NULL OR (started_at IS NOT NULL AND ready_at >= started_at)) AND (status <> 'preparing' OR started_at IS NOT NULL) AND (status <> 'ready' OR ready_at IS NOT NULL)",
        ),
    )
    events = table(
        "kitchen_ticket_events",
        pk(),
        tenant(),
        uid("order_id"),
        uid("ticket_id"),
        uid("actor_user_id", True),
        sa.Column("event_type", sa.String(50), nullable=False),
        sa.Column(
            "details", JSONB, nullable=False, server_default=sa.text("'{}'::jsonb")
        ),
        stamp("created_at"),
        fk(
            "event_ticket",
            ["restaurant_id", "order_id", "ticket_id"],
            tickets.name,
            ["restaurant_id", "order_id", "id"],
        ),
        ck("event_type", "length(btrim(event_type)) > 0"),
    )
    settings = table(
        "kitchen_settings",
        sa.Column(
            "restaurant_id",
            sa.Uuid(),
            sa.ForeignKey("restaurants.id"),
            primary_key=True,
        ),
        uid("default_station_id", True),
        sa.Column("target_minutes", sa.Integer, nullable=False, server_default="20"),
        parent("settings_station", "default_station_id", stations.name),
        ck("settings_target", "target_minutes BETWEEN 1 AND 1440"),
        stamp("updated_at"),
    )
    sa.Index(
        "ix71_ticket_queue",
        tickets.c.restaurant_id,
        tickets.c.station_id,
        tickets.c.status,
        tickets.c.priority,
        tickets.c.created_at,
    )
    sa.Index("ix71_item_ticket", items.c.ticket_id)
    sa.Index("ix71_event_ticket", events.c.ticket_id, events.c.created_at)
    return stations, assignments, tickets, items, events, settings
