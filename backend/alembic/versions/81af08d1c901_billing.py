import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB


def define(m):
    def tenant(primary=False):
        return sa.Column("restaurant_id", sa.Uuid(), sa.ForeignKey("restaurants.id"), primary_key=primary, nullable=False)
    def uid(name, **kw):
        return sa.Column(name, sa.Uuid(), nullable=False, **kw)
    def ts():
        return sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now())
    settings = sa.Table("billing_settings", m, tenant(True), sa.Column("inclusive", sa.Boolean, nullable=False), sa.Column("classification", sa.String(10), nullable=False), sa.CheckConstraint("classification IN ('none','intra','inter')", name="ck81_classification"))
    seq = sa.Table("billing_sequences", m, tenant(True), sa.Column("last_number", sa.BigInteger, nullable=False), sa.CheckConstraint("last_number > 0", name="ck81_sequence"))
    bills = sa.Table("bills", m, uid("id", primary_key=True), tenant(), uid("actor_user_id"), sa.Column("status", sa.String(12), nullable=False), sa.Column("invoice_number", sa.String(32)), sa.Column("currency", sa.String(3), nullable=False), sa.Column("snapshot", JSONB, nullable=False), sa.Column("total", sa.Numeric(14,2), nullable=False), ts(), sa.UniqueConstraint("restaurant_id","id",name="uq81_bill_scope"), sa.UniqueConstraint("restaurant_id","invoice_number",name="uq81_invoice"), sa.CheckConstraint("total >= 0 AND ((status = 'finalized' AND invoice_number IS NOT NULL) OR (status IN ('draft','cancelled') AND invoice_number IS NULL))", name="ck81_bill_state"))
    links = sa.Table("bill_orders", m, tenant(), uid("bill_id", primary_key=True), uid("order_id", primary_key=True), sa.ForeignKeyConstraint(["restaurant_id","bill_id"],["bills.restaurant_id","bills.id"],name="fk81_bill"), sa.ForeignKeyConstraint(["restaurant_id","order_id"],["orders.restaurant_id","orders.id"],name="fk81_order"), sa.UniqueConstraint("restaurant_id","order_id",name="uq81_order"))
    events = sa.Table("bill_events", m, uid("id",primary_key=True), tenant(), uid("bill_id"), uid("actor_user_id"), sa.Column("action",sa.String(20),nullable=False), ts(), sa.ForeignKeyConstraint(["restaurant_id","bill_id"],["bills.restaurant_id","bills.id"],name="fk81_event"))
    return settings, seq, bills, links, events

from alembic import op  # noqa: E402

revision = "81af08d1c901"
down_revision = "71af07d1c901"
branch_labels = None
depends_on = None


def tables():
    m = sa.MetaData()
    sa.Table("restaurants", m, sa.Column("id", sa.Uuid(), primary_key=True))
    sa.Table("orders", m, sa.Column("id", sa.Uuid(), primary_key=True), sa.Column("restaurant_id", sa.Uuid()))
    return define(m)


def upgrade():
    for t in tables():
        t.create(op.get_bind())
        op.execute(f"ALTER TABLE {t.name} ENABLE ROW LEVEL SECURITY")
        op.execute(f"REVOKE ALL ON {t.name} FROM PUBLIC, anon, authenticated")
    op.execute("""CREATE FUNCTION phase81_bill_guard() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN
    IF TG_OP = 'DELETE' OR OLD.status <> 'draft' THEN RAISE EXCEPTION 'Immutable bill'; END IF;
    IF NEW.status NOT IN ('finalized','cancelled') OR (to_jsonb(NEW) - 'status' - 'invoice_number') IS DISTINCT FROM (to_jsonb(OLD) - 'status' - 'invoice_number') THEN RAISE EXCEPTION 'Invalid bill transition'; END IF;
    RETURN NEW; END $$""")
    op.execute("CREATE TRIGGER phase81_bill_guard BEFORE UPDATE OR DELETE ON bills FOR EACH ROW EXECUTE FUNCTION phase81_bill_guard()")
    op.execute("""CREATE FUNCTION phase81_event_guard() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN RAISE EXCEPTION 'Immutable billing event'; END $$""")
    op.execute("CREATE TRIGGER phase81_event_guard BEFORE UPDATE OR DELETE ON bill_events FOR EACH ROW EXECUTE FUNCTION phase81_event_guard()")


def downgrade():
    for t in tables():
        if op.get_bind().execute(sa.text(f"SELECT count(*) FROM {t.name}")).scalar():
            raise RuntimeError("Billing downgrade requires empty tables")
    for t in reversed(tables()):
        t.drop(op.get_bind())
    op.execute("DROP FUNCTION phase81_bill_guard()")
    op.execute("DROP FUNCTION phase81_event_guard()")
