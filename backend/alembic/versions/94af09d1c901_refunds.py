"""Immutable refund ledger."""

from alembic import op
import sqlalchemy as sa


def define(metadata):
    return sa.Table(
        "payment_refunds", metadata,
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
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(["restaurant_id", "payment_id", "bill_id"], ["payment_transactions.restaurant_id", "payment_transactions.id", "payment_transactions.bill_id"], name="fk94_refund_payment"),
        sa.UniqueConstraint("restaurant_id", "idempotency_key", name="uq94_refund_key"),
        sa.UniqueConstraint("restaurant_id", "method", "reference", name="uq94_refund_reference"),
        sa.CheckConstraint("amount > 0 AND amount::text NOT IN ('NaN','Infinity','-Infinity')", name="ck94_refund_amount"),
        sa.CheckConstraint("length(reason)>0 AND reason !~ '^[[:space:]]|[[:space:]]$'", name="ck94_refund_reason"),
        sa.CheckConstraint("length(idempotency_key)>0 AND idempotency_key !~ '^[[:space:]]|[[:space:]]$'", name="ck94_refund_key"),
        sa.CheckConstraint("(method='cash' AND reference IS NULL) OR (method IN ('upi','debit_card','credit_card','bank_transfer') AND reference IS NOT NULL AND length(reference)>0 AND reference !~ '^[[:space:]]|[[:space:]]$')", name="ck94_refund_method"),
        sa.Index("ix94_refund_payment", "restaurant_id", "payment_id", "created_at"),
        sa.Index("ix94_refund_history", "restaurant_id", "created_at"),
    )

revision = "94af09d1c901"
down_revision = "93af09d1c901"
branch_labels = None
depends_on = None

def upgrade():
    op.execute("SET LOCAL lock_timeout = '10s'")
    op.create_unique_constraint("uq94_payment_scope", "payment_transactions", ["restaurant_id", "id", "bill_id"])
    metadata = sa.MetaData()
    sa.Table("payment_transactions", metadata, sa.Column("restaurant_id", sa.Uuid()), sa.Column("id", sa.Uuid()), sa.Column("bill_id", sa.Uuid()))
    define(metadata).create(op.get_bind())
    op.execute("ALTER TABLE public.payment_refunds ENABLE ROW LEVEL SECURITY")
    op.execute("REVOKE ALL ON public.payment_refunds FROM PUBLIC, anon, authenticated")
    op.execute("""
CREATE FUNCTION public.phase94_refund_guard() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE original public.payment_transactions%ROWTYPE; refunded numeric;
BEGIN
 IF TG_OP <> 'INSERT' THEN RAISE EXCEPTION 'Refund records are immutable'; END IF;
 IF current_setting('transaction_isolation') <> 'read committed' THEN RAISE EXCEPTION 'Refund insertion requires READ COMMITTED' USING ERRCODE='0A000'; END IF;
 SELECT * INTO original FROM public.payment_transactions WHERE restaurant_id=NEW.restaurant_id AND id=NEW.payment_id AND bill_id=NEW.bill_id FOR UPDATE;
 IF NOT FOUND OR original.currency <> NEW.currency OR original.method <> NEW.method THEN RAISE EXCEPTION 'Invalid original payment'; END IF;
 SELECT coalesce(sum(amount),0) INTO refunded FROM public.payment_refunds WHERE restaurant_id=NEW.restaurant_id AND payment_id=NEW.payment_id;
 IF refunded + NEW.amount > original.amount THEN RAISE EXCEPTION 'Over-refund'; END IF;
 RETURN NEW;
END $$;
""")
    op.execute("""CREATE TRIGGER phase94_refund_guard BEFORE INSERT OR UPDATE OR DELETE ON public.payment_refunds FOR EACH ROW EXECUTE FUNCTION public.phase94_refund_guard();
""")
    op.execute("""CREATE TRIGGER phase94_refund_truncate BEFORE TRUNCATE ON public.payment_refunds FOR EACH STATEMENT EXECUTE FUNCTION public.phase94_refund_guard();
""")

def downgrade():
    raise RuntimeError("Refund migration is forward-only; restore verified database backup")
