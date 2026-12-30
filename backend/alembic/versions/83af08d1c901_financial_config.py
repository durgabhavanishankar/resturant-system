import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

from alembic import op

revision = "83af08d1c901"
down_revision = "82af08d1c901"
branch_labels = None
depends_on = None


def upgrade():
    m = sa.MetaData()
    sa.Table("restaurants", m, sa.Column("id", sa.Uuid(), primary_key=True))

    def tenant(primary=False):
        return sa.Column(
            "restaurant_id",
            sa.Uuid(),
            sa.ForeignKey("restaurants.id"),
            primary_key=primary,
            nullable=False,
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
    for name in ("billing_financial_config", "billing_year_sequences"):
        m.tables[name].create(op.get_bind())
        op.execute(f"ALTER TABLE {name} ENABLE ROW LEVEL SECURITY")
        op.execute(f"REVOKE ALL ON {name} FROM PUBLIC, anon, authenticated")


def downgrade():
    for name in ("billing_year_sequences", "billing_financial_config"):
        if op.get_bind().execute(sa.text(f"SELECT count(*) FROM {name}")).scalar():
            raise RuntimeError(
                "Financial configuration downgrade requires empty tables"
            )
    op.drop_table("billing_year_sequences")
    op.drop_table("billing_financial_config")
