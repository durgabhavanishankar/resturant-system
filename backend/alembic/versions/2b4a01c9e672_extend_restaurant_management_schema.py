"""Extend restaurant management schema.

Revision ID: 2b4a01c9e672
Revises: 4fae09e5e457
"""

from typing import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "2b4a01c9e672"

down_revision: str | None = "4fae09e5e457"

branch_labels: str | Sequence[str] | None = None

depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # ==========================================
    # RESTAURANT PROFILE
    # ==========================================

    op.add_column(
        "restaurants",
        sa.Column(
            "description",
            sa.Text(),
            nullable=True,
        ),
    )

    op.add_column(
        "restaurants",
        sa.Column(
            "email",
            sa.String(length=255),
            nullable=True,
        ),
    )

    op.add_column(
        "restaurants",
        sa.Column(
            "phone",
            sa.String(length=30),
            nullable=True,
        ),
    )

    # ==========================================
    # RESTAURANT ADDRESS
    # ==========================================

    op.add_column(
        "restaurants",
        sa.Column(
            "address_line_1",
            sa.String(length=255),
            nullable=True,
        ),
    )

    op.add_column(
        "restaurants",
        sa.Column(
            "address_line_2",
            sa.String(length=255),
            nullable=True,
        ),
    )

    op.add_column(
        "restaurants",
        sa.Column(
            "city",
            sa.String(length=100),
            nullable=True,
        ),
    )

    op.add_column(
        "restaurants",
        sa.Column(
            "state",
            sa.String(length=100),
            nullable=True,
        ),
    )

    op.add_column(
        "restaurants",
        sa.Column(
            "postal_code",
            sa.String(length=20),
            nullable=True,
        ),
    )

    op.add_column(
        "restaurants",
        sa.Column(
            "country",
            sa.String(length=2),
            server_default="IN",
            nullable=False,
        ),
    )

    # ==========================================
    # REGIONAL SETTINGS
    # ==========================================

    op.add_column(
        "restaurants",
        sa.Column(
            "timezone",
            sa.String(length=100),
            server_default="Asia/Kolkata",
            nullable=False,
        ),
    )

    # ==========================================
    # TAX CONFIGURATION
    # ==========================================

    op.add_column(
        "restaurants",
        sa.Column(
            "gstin",
            sa.String(length=15),
            nullable=True,
        ),
    )

    op.add_column(
        "restaurants",
        sa.Column(
            "tax_enabled",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
    )

    op.add_column(
        "restaurants",
        sa.Column(
            "tax_rate",
            sa.Numeric(precision=5, scale=2),
            server_default=sa.text("0.00"),
            nullable=False,
        ),
    )

    # ==========================================
    # BRANDING AND OPERATING HOURS
    # ==========================================

    op.add_column(
        "restaurants",
        sa.Column(
            "logo_url",
            sa.Text(),
            nullable=True,
        ),
    )

    op.add_column(
        "restaurants",
        sa.Column(
            "operating_hours",
            postgresql.JSONB(
                none_as_null=True,
            ),
            nullable=True,
        ),
    )

    # ==========================================
    # RESTAURANT STATUS AND AUDIT TIMESTAMP
    # ==========================================

    op.add_column(
        "restaurants",
        sa.Column(
            "is_active",
            sa.Boolean(),
            server_default=sa.text("true"),
            nullable=False,
        ),
    )

    op.add_column(
        "restaurants",
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )

    # ==========================================
    # STAFF MEMBERSHIP EXTENSIONS
    # ==========================================

    op.add_column(
        "staff_members",
        sa.Column(
            "is_active",
            sa.Boolean(),
            server_default=sa.text("true"),
            nullable=False,
        ),
    )

    op.add_column(
        "staff_members",
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )

    op.add_column(
        "staff_members",
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )

    # ==========================================
    # RESTAURANT CHECK CONSTRAINTS
    # ==========================================

    op.create_check_constraint(
        "ck_restaurant_name_length",
        "restaurants",
        "char_length(btrim(name)) BETWEEN 2 AND 200",
    )

    op.create_check_constraint(
        "ck_restaurant_slug_format",
        "restaurants",
        "slug ~ '^[a-z0-9]+(-[a-z0-9]+)*$'",
    )

    op.create_check_constraint(
        "ck_restaurant_country_format",
        "restaurants",
        "country ~ '^[A-Z]{2}$'",
    )

    op.create_check_constraint(
        "ck_restaurant_currency_format",
        "restaurants",
        "currency ~ '^[A-Z]{3}$'",
    )

    op.create_check_constraint(
        "ck_restaurant_tax_rate",
        "restaurants",
        "tax_rate >= 0 AND tax_rate <= 100",
    )

    op.create_check_constraint(
        "ck_restaurant_timezone_not_empty",
        "restaurants",
        "char_length(btrim(timezone)) > 0",
    )

    # ==========================================
    # STAFF CHECK CONSTRAINTS
    # ==========================================

    op.create_check_constraint(
        "ck_staff_member_role",
        "staff_members",
        (
            "role IN ("
            "'owner', "
            "'admin', "
            "'manager', "
            "'waiter', "
            "'kitchen', "
            "'cashier', "
            "'staff'"
            ")"
        ),
    )

    op.create_check_constraint(
        "ck_staff_member_full_name",
        "staff_members",
        "char_length(btrim(full_name)) BETWEEN 1 AND 150",
    )

    # ==========================================
    # MEMBERSHIP LOOKUP INDEX
    # ==========================================

    op.create_index(
        "ix_staff_members_user_active",
        "staff_members",
        ["user_id", "is_active"],
        unique=False,
    )


def downgrade() -> None:
    raise RuntimeError(
        "Automatic downgrade is disabled because removing "
        "restaurant management columns may cause data loss. "
        "Use a reviewed recovery migration instead."
    )
