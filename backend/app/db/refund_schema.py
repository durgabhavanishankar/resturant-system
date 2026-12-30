import sqlalchemy as sa


def define(metadata):
    return sa.Table(
        "payment_refunds",
        metadata,
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("restaurant_id", sa.Uuid(), nullable=False),
        sa.Column("payment_id", sa.Uuid(), nullable=False),
        sa.Column("bill_id", sa.Uuid(), nullable=False),
        sa.Column("actor_user_id", sa.Uuid(), nullable=False),
        sa.Column("amount", sa.Numeric(14, 2), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False),
        sa.Column("method", sa.String(20), nullable=False),
        sa.Column("reason", sa.String(500), nullable=False),
        sa.Column("reference", sa.String(128)),
        sa.Column("idempotency_key", sa.String(128), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.ForeignKeyConstraint(
            ["restaurant_id", "payment_id", "bill_id"],
            [
                "payment_transactions.restaurant_id",
                "payment_transactions.id",
                "payment_transactions.bill_id",
            ],
            name="fk94_refund_payment",
        ),
        sa.UniqueConstraint("restaurant_id", "idempotency_key", name="uq94_refund_key"),
        sa.UniqueConstraint(
            "restaurant_id", "method", "reference", name="uq94_refund_reference"
        ),
        sa.CheckConstraint(
            "amount > 0 AND amount::text NOT IN ('NaN','Infinity','-Infinity')",
            name="ck94_refund_amount",
        ),
        sa.CheckConstraint(
            "length(reason)>0 AND reason !~ '^[[:space:]]|[[:space:]]$'",
            name="ck94_refund_reason",
        ),
        sa.CheckConstraint(
            "length(idempotency_key)>0 AND idempotency_key !~ '^[[:space:]]|[[:space:]]$'",
            name="ck94_refund_key",
        ),
        sa.CheckConstraint(
            "(method='cash' AND reference IS NULL) OR (method IN ('upi','debit_card','credit_card','bank_transfer') AND reference IS NOT NULL AND length(reference)>0 AND reference !~ '^[[:space:]]|[[:space:]]$')",
            name="ck94_refund_method",
        ),
        sa.Index("ix94_refund_payment", "restaurant_id", "payment_id", "created_at"),
        sa.Index("ix94_refund_history", "restaurant_id", "created_at"),
    )
