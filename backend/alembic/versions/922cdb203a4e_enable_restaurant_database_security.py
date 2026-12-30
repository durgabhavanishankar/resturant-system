"""enable restaurant database security

Revision ID: 922cdb203a4e
Revises: 9b29d22dddb5
Create Date: 2026-11-24 11:20:35.140903

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '922cdb203a4e'
down_revision: Union[str, Sequence[str], None] = '9b29d22dddb5'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


TABLES = (
    "restaurants",
    "staff_members",
    "restaurant_tables",
    "menu_categories",
    "menu_items",
    "table_sessions",
    "orders",
    "order_items",
    "payments",
    "invoices",
)


def upgrade() -> None:
    for table in TABLES:
        op.execute(
            f'ALTER TABLE public."{table}" '
            "ENABLE ROW LEVEL SECURITY"
        )

        op.execute(
            f'REVOKE ALL PRIVILEGES ON TABLE '
            f'public."{table}" '
            "FROM PUBLIC, anon, authenticated"
        )


def downgrade() -> None:
    raise RuntimeError(
        "Automatic rollback of database security is disabled. "
        "Create a reviewed migration to change access permissions."
    )

