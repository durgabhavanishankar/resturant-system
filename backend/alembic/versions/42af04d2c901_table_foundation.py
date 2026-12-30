"""Extend existing restaurant tables without replacing identifiers."""
import sqlalchemy as sa
from alembic import op

revision = "42af04d2c901"
down_revision = "31af04d2c901"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("LOCK TABLE public.restaurant_tables IN ACCESS EXCLUSIVE MODE")
    op.execute("""DO $$ BEGIN IF EXISTS (SELECT 1 FROM public.restaurant_tables
        WHERE table_number NOT BETWEEN 1 AND 999999 OR capacity NOT BETWEEN 1 AND 100)
        THEN RAISE EXCEPTION 'Existing table number or capacity outside supported range'; END IF; END $$""")
    for column in (
        sa.Column("table_name", sa.String(100), nullable=True),
        sa.Column("section", sa.String(100), nullable=True),
        sa.Column("qr_version", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column("qr_rotated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    ):
        op.add_column("restaurant_tables", column)
    for name, condition in (
        ("ck_table_number", "table_number BETWEEN 1 AND 999999"),
        ("ck_table_capacity", "capacity BETWEEN 1 AND 100"),
        ("ck_table_qr_version", "qr_version >= 1"),
        ("ck_table_name", "table_name IS NULL OR length(btrim(table_name)) BETWEEN 1 AND 100"),
        ("ck_table_section", "section IS NULL OR length(btrim(section)) BETWEEN 1 AND 100"),
    ):
        op.create_check_constraint(name, "restaurant_tables", condition)
    op.execute("ALTER TABLE public.restaurant_tables ENABLE ROW LEVEL SECURITY")
    op.execute("REVOKE ALL PRIVILEGES ON TABLE public.restaurant_tables FROM PUBLIC, anon, authenticated")


def downgrade():
    raise RuntimeError("Destructive table foundation downgrade is disabled")
