import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB


def define(m):
    def tenant(primary=False):
        return sa.Column(
            "restaurant_id",
            sa.Uuid(),
            sa.ForeignKey("restaurants.id"),
            primary_key=primary,
            nullable=False,
        )

    def uid(name, **kw):
        return sa.Column(name, sa.Uuid(), nullable=False, **kw)

    def ts():
        return sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        )

    settings = sa.Table(
        "billing_settings",
        m,
        tenant(True),
        sa.Column("inclusive", sa.Boolean, nullable=False),
        sa.Column("classification", sa.String(10), nullable=False),
        sa.CheckConstraint(
            "classification IN ('none','intra','inter')", name="ck81_classification"
        ),
    )
    seq = sa.Table(
        "billing_sequences",
        m,
        tenant(True),
        sa.Column("last_number", sa.BigInteger, nullable=False),
        sa.CheckConstraint("last_number > 0", name="ck81_sequence"),
    )
    bills = sa.Table(
        "bills",
        m,
        uid("id", primary_key=True),
        tenant(),
        uid("actor_user_id"),
        sa.Column("status", sa.String(12), nullable=False),
        sa.Column("invoice_number", sa.String(32)),
        sa.Column("currency", sa.String(3), nullable=False),
        sa.Column("snapshot", JSONB, nullable=False),
        sa.Column("total", sa.Numeric(14, 2), nullable=False),
        ts(),
        sa.UniqueConstraint("restaurant_id", "id", name="uq81_bill_scope"),
        sa.UniqueConstraint("restaurant_id", "invoice_number", name="uq81_invoice"),
        sa.CheckConstraint(
            "total >= 0 AND ((status = 'finalized' AND invoice_number IS NOT NULL) OR (status IN ('draft','cancelled') AND invoice_number IS NULL))",
            name="ck81_bill_state",
        ),
    )
    links = sa.Table(
        "bill_orders",
        m,
        tenant(),
        uid("bill_id", primary_key=True),
        uid("order_id", primary_key=True),
        sa.ForeignKeyConstraint(
            ["restaurant_id", "bill_id"],
            ["bills.restaurant_id", "bills.id"],
            name="fk81_bill",
        ),
        sa.ForeignKeyConstraint(
            ["restaurant_id", "order_id"],
            ["orders.restaurant_id", "orders.id"],
            name="fk81_order",
        ),
        sa.UniqueConstraint("restaurant_id", "order_id", name="uq81_order"),
    )
    events = sa.Table(
        "bill_events",
        m,
        uid("id", primary_key=True),
        tenant(),
        uid("bill_id"),
        uid("actor_user_id"),
        sa.Column("action", sa.String(20), nullable=False),
        ts(),
        sa.ForeignKeyConstraint(
            ["restaurant_id", "bill_id"],
            ["bills.restaurant_id", "bills.id"],
            name="fk81_event",
        ),
    )
    sa.Table(
        "billing_financial_config",
        m,
        tenant(True),
        sa.Column("item_rates", JSONB, nullable=False),
        sa.Column("charge_rate", sa.Numeric(5, 2)),
        sa.Column("round_to_rupee", sa.Boolean, nullable=False),
        sa.CheckConstraint("charge_rate BETWEEN 0 AND 100", name="ck83_charge_rate"),
    )
    sa.Table(
        "billing_year_sequences",
        m,
        tenant(True),
        sa.Column("financial_year", sa.Integer, primary_key=True),
        sa.Column("last_number", sa.BigInteger, nullable=False),
        sa.CheckConstraint(
            "financial_year BETWEEN 2000 AND 2099 AND last_number BETWEEN 1 AND 999999999",
            name="ck83_year_sequence",
        ),
    )
    return settings, seq, bills, links, events
