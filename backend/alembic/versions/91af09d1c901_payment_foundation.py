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
        sa.Index("ix91_payment_bill", "restaurant_id", "bill_id", "created_at"),
    )


from alembic import op  # noqa: E402

revision = "91af09d1c901"
down_revision = "83af08d1c901"
branch_labels = None
depends_on = None


def upgrade():
    metadata = sa.MetaData()
    sa.Table(
        "bills",
        metadata,
        sa.Column("restaurant_id", sa.Uuid(), primary_key=True),
        sa.Column("id", sa.Uuid(), primary_key=True),
    )
    define(metadata).create(op.get_bind())
    op.execute("ALTER TABLE payment_transactions ENABLE ROW LEVEL SECURITY")
    op.execute("REVOKE ALL ON payment_transactions FROM PUBLIC, anon, authenticated")
    op.execute("""CREATE FUNCTION phase91_payment_guard() RETURNS trigger LANGUAGE plpgsql AS $$
    DECLARE bill_total numeric; bill_status text; bill_currency text; paid numeric;
    BEGIN
      IF TG_OP <> 'INSERT' THEN RAISE EXCEPTION 'Payment records are immutable'; END IF;
      SELECT total, status, currency INTO bill_total, bill_status, bill_currency FROM bills
        WHERE restaurant_id=NEW.restaurant_id AND id=NEW.bill_id FOR UPDATE;
      IF NOT FOUND OR bill_status <> 'finalized' OR bill_currency <> NEW.currency THEN
        RAISE EXCEPTION 'Invalid payment bill'; END IF;
      SELECT coalesce(sum(amount),0) INTO paid FROM payment_transactions WHERE restaurant_id=NEW.restaurant_id AND bill_id=NEW.bill_id;
      IF paid + NEW.amount > bill_total THEN RAISE EXCEPTION 'Overpayment'; END IF;
      RETURN NEW;
    END $$""")
    op.execute(
        "CREATE TRIGGER phase91_payment_guard BEFORE INSERT OR UPDATE OR DELETE ON payment_transactions FOR EACH ROW EXECUTE FUNCTION phase91_payment_guard()"
    )


def downgrade():
    if (
        op.get_bind()
        .execute(sa.text("SELECT count(*) FROM payment_transactions"))
        .scalar()
    ):
        raise RuntimeError("Payment downgrade requires an empty ledger")
    op.drop_table("payment_transactions")
    op.execute("DROP FUNCTION phase91_payment_guard()")
