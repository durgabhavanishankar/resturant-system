import sqlalchemy as sa


def define(metadata):
    return sa.Table(
        "payment_transactions",
        metadata,
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("restaurant_id", sa.Uuid(), nullable=False),
        sa.Column("bill_id", sa.Uuid(), nullable=False),
        sa.Column("actor_user_id", sa.Uuid(), nullable=False),
        sa.Column("method", sa.String(20), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False),
        sa.Column("amount", sa.Numeric(14, 2), nullable=False),
        sa.Column("cash_received", sa.Numeric(14, 2)),
        sa.Column("reference", sa.String(128)),
        sa.Column("idempotency_key", sa.String(128), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.ForeignKeyConstraint(
            ["restaurant_id", "bill_id"],
            ["bills.restaurant_id", "bills.id"],
            name="fk91_payment_bill",
        ),
        sa.UniqueConstraint(
            "restaurant_id", "id", "bill_id", name="uq94_payment_scope"
        ),
        sa.UniqueConstraint(
            "restaurant_id", "idempotency_key", name="uq91_payment_key"
        ),
        sa.UniqueConstraint(
            "restaurant_id", "method", "reference", name="uq91_payment_reference"
        ),
        sa.CheckConstraint("amount > 0", name="ck91_payment_amount"),
        sa.CheckConstraint(
            "length(trim(idempotency_key)) > 0", name="ck91_payment_key"
        ),
        sa.CheckConstraint(
            "(method = 'cash' AND cash_received IS NOT NULL AND cash_received >= amount AND reference IS NULL) OR (method IN ('upi','debit_card','credit_card','bank_transfer') AND cash_received IS NULL AND reference IS NOT NULL AND length(trim(reference)) > 0)",
            name="ck91_payment_method",
        ),
        sa.CheckConstraint(
            "amount::text NOT IN ('NaN', 'Infinity', '-Infinity')",
            name="ck92_amount_finite",
        ),
        sa.CheckConstraint(
            "cash_received IS NULL OR cash_received::text NOT IN ('NaN', 'Infinity', '-Infinity')",
            name="ck92_cash_finite",
        ),
        sa.CheckConstraint(
            "idempotency_key !~ '^[[:space:]]|[[:space:]]$' AND length(idempotency_key) > 0",
            name="ck92_key_normalized",
        ),
        sa.CheckConstraint(
            "reference IS NULL OR (reference !~ '^[[:space:]]|[[:space:]]$' AND length(reference) > 0)",
            name="ck92_reference_normalized",
        ),
        sa.Index("ix91_payment_bill", "restaurant_id", "bill_id", "created_at"),
    )
