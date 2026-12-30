"""Enforce safe isolation for payment ledger inserts."""

from alembic import op

revision = "93af09d1c901"
down_revision = "92af09d1c901"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("SET LOCAL lock_timeout = '10s'")
    op.execute("SET LOCAL statement_timeout = '60s'")
    op.execute("LOCK TABLE public.payment_transactions IN ACCESS EXCLUSIVE MODE")
    op.execute(
        """
CREATE OR REPLACE FUNCTION public.phase91_payment_guard()
 RETURNS trigger
 LANGUAGE plpgsql
AS $function$
    DECLARE bill_total numeric; bill_status text; bill_currency text; paid numeric;
    BEGIN
      IF TG_OP <> 'INSERT' THEN RAISE EXCEPTION 'Payment records are immutable'; END IF;
      IF current_setting('transaction_isolation') <> 'read committed' THEN
        RAISE EXCEPTION 'Payment insertion requires READ COMMITTED isolation'
          USING ERRCODE = '0A000';
      END IF;
      SELECT total, status, currency INTO bill_total, bill_status, bill_currency FROM public.bills
        WHERE restaurant_id=NEW.restaurant_id AND id=NEW.bill_id FOR UPDATE;
      IF NOT FOUND OR bill_status <> 'finalized' OR bill_currency <> NEW.currency THEN
        RAISE EXCEPTION 'Invalid payment bill'; END IF;
      IF bill_total::text IN ('NaN', 'Infinity', '-Infinity') THEN RAISE EXCEPTION 'Non-finite invoice total'; END IF;
      SELECT coalesce(sum(amount),0) INTO paid FROM public.payment_transactions WHERE restaurant_id=NEW.restaurant_id AND bill_id=NEW.bill_id;
      IF paid + NEW.amount > bill_total THEN RAISE EXCEPTION 'Overpayment'; END IF;
      RETURN NEW;
    END $function$;
        """
    )


def downgrade() -> None:
    raise RuntimeError(
        "Financial isolation hardening is forward-only; "
        "restore a verified database backup if required"
    )
