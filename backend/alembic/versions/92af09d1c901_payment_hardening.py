"""Harden immutable payment ledger without rewriting records."""

from alembic import op

revision = "92af09d1c901"
down_revision = "91af09d1c901"
branch_labels = None
depends_on = None


def upgrade():
    op.create_check_constraint(
        "ck92_amount_finite",
        "payment_transactions",
        "amount::text NOT IN ('NaN', 'Infinity', '-Infinity')",
        schema="public",
    )
    op.create_check_constraint(
        "ck92_cash_finite",
        "payment_transactions",
        "cash_received IS NULL OR cash_received::text NOT IN ('NaN', 'Infinity', '-Infinity')",
        schema="public",
    )
    op.create_check_constraint(
        "ck92_key_normalized",
        "payment_transactions",
        "idempotency_key !~ '^[[:space:]]|[[:space:]]$' AND length(idempotency_key) > 0",
        schema="public",
    )
    op.create_check_constraint(
        "ck92_reference_normalized",
        "payment_transactions",
        "reference IS NULL OR (reference !~ '^[[:space:]]|[[:space:]]$' AND length(reference) > 0)",
        schema="public",
    )
    op.execute(
        "CREATE OR REPLACE FUNCTION phase91_payment_guard() RETURNS trigger LANGUAGE plpgsql AS $$\n    DECLARE bill_total numeric; bill_status text; bill_currency text; paid numeric;\n    BEGIN\n      IF TG_OP <> 'INSERT' THEN RAISE EXCEPTION 'Payment records are immutable'; END IF;\n      SELECT total, status, currency INTO bill_total, bill_status, bill_currency FROM public.bills\n        WHERE restaurant_id=NEW.restaurant_id AND id=NEW.bill_id FOR UPDATE;\n      IF NOT FOUND OR bill_status <> 'finalized' OR bill_currency <> NEW.currency THEN\n        RAISE EXCEPTION 'Invalid payment bill'; END IF;\n      IF bill_total::text IN ('NaN', 'Infinity', '-Infinity') THEN RAISE EXCEPTION 'Non-finite invoice total'; END IF;\n      SELECT coalesce(sum(amount),0) INTO paid FROM public.payment_transactions WHERE restaurant_id=NEW.restaurant_id AND bill_id=NEW.bill_id;\n      IF paid + NEW.amount > bill_total THEN RAISE EXCEPTION 'Overpayment'; END IF;\n      RETURN NEW;\n    END $$"
    )
    op.execute(
        """CREATE FUNCTION public.phase92_truncate_guard() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN RAISE EXCEPTION 'Payment ledger cannot be truncated'; END $$"""
    )
    op.execute(
        "CREATE TRIGGER phase92_truncate_guard BEFORE TRUNCATE ON public.payment_transactions FOR EACH STATEMENT EXECUTE FUNCTION public.phase92_truncate_guard()"
    )


def downgrade():
    raise RuntimeError(
        "Financial hardening is forward-only; restore a verified database backup if required"
    )
