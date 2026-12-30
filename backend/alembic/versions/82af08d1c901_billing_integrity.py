from alembic import op

revision = "82af08d1c901"
down_revision = "81af08d1c901"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""CREATE FUNCTION phase82_link_guard() RETURNS trigger LANGUAGE plpgsql AS $$
    DECLARE state text;
    BEGIN
      IF TG_OP = 'UPDATE' THEN RAISE EXCEPTION 'Immutable bill link'; END IF;
      IF TG_OP = 'DELETE' THEN
        SELECT status INTO state FROM bills WHERE restaurant_id=OLD.restaurant_id AND id=OLD.bill_id FOR UPDATE;
        IF state IS DISTINCT FROM 'draft' THEN RAISE EXCEPTION 'Immutable bill link'; END IF;
        RETURN OLD;
      END IF;
      SELECT status INTO state FROM bills WHERE restaurant_id=NEW.restaurant_id AND id=NEW.bill_id FOR UPDATE;
      IF state IS DISTINCT FROM 'draft' THEN RAISE EXCEPTION 'Bill must be draft'; END IF;
      RETURN NEW;
    END $$""")
    op.execute(
        "CREATE TRIGGER phase82_link_guard BEFORE INSERT OR UPDATE OR DELETE ON bill_orders FOR EACH ROW EXECUTE FUNCTION phase82_link_guard()"
    )
    op.execute("""CREATE FUNCTION phase82_insert_guard() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN
      IF NEW.status <> 'draft' THEN RAISE EXCEPTION 'Initial bill must be draft'; END IF;
      RETURN NEW;
    END $$""")
    op.execute(
        "CREATE TRIGGER phase82_insert_guard BEFORE INSERT ON bills FOR EACH ROW EXECUTE FUNCTION phase82_insert_guard()"
    )


def downgrade():
    op.execute("DROP TRIGGER phase82_insert_guard ON bills")
    op.execute("DROP FUNCTION phase82_insert_guard()")
    op.execute("DROP TRIGGER phase82_link_guard ON bill_orders")
    op.execute("DROP FUNCTION phase82_link_guard()")
