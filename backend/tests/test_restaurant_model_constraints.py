import pytest
from sqlalchemy import CheckConstraint, UniqueConstraint
from sqlalchemy.dialects import postgresql
from sqlalchemy.schema import CreateTable

from app.db.base import Base
from app.db.models import (
    STAFF_ROLE_CHECK_SQL,
    STAFF_ROLE_VALUES,
    Restaurant,
    StaffMember,
    StaffRole,
)

pytestmark = pytest.mark.unit


def get_check_constraints(model):
    return {
        constraint.name: constraint
        for constraint in model.__table__.constraints
        if isinstance(constraint, CheckConstraint)
    }


class TestStaffRoleEnumeration:
    def test_supported_role_values(self):
        assert set(STAFF_ROLE_VALUES) == {
            "owner",
            "admin",
            "manager",
            "waiter",
            "kitchen",
            "cashier",
            "staff",
        }

    def test_owner_role(self):
        assert StaffRole.owner.value == "owner"

    def test_invalid_role_rejected_by_enum(self):
        with pytest.raises(ValueError):
            StaffRole("superadmin")

    def test_authentication_role_not_business_role(self):
        with pytest.raises(ValueError):
            StaffRole("authenticated")

    def test_role_constraint_contains_all_roles(self):
        for role in STAFF_ROLE_VALUES:
            assert f"'{role}'" in STAFF_ROLE_CHECK_SQL


class TestRestaurantConstraints:
    @pytest.mark.parametrize(
        "constraint_name",
        [
            "ck_restaurant_name_length",
            "ck_restaurant_slug_format",
            "ck_restaurant_country_format",
            "ck_restaurant_currency_format",
            "ck_restaurant_tax_rate",
            "ck_restaurant_timezone_not_empty",
        ],
    )
    def test_required_check_constraints(self, constraint_name):
        constraints = get_check_constraints(Restaurant)

        assert constraint_name in constraints

    def test_slug_unique(self):
        assert Restaurant.__table__.c.slug.unique is True

    def test_restaurant_column_count(self):
        assert len(Restaurant.__table__.columns) == 22

    def test_required_fields_not_nullable(self):
        required_fields = [
            "id",
            "name",
            "slug",
            "country",
            "currency",
            "timezone",
            "tax_enabled",
            "tax_rate",
            "is_active",
            "created_at",
            "updated_at",
        ]

        for field in required_fields:
            assert Restaurant.__table__.c[field].nullable is False

    def test_postgresql_table_compilation(self):
        ddl = str(
            CreateTable(Restaurant.__table__).compile(dialect=postgresql.dialect())
        )

        for constraint_name in get_check_constraints(Restaurant):
            assert constraint_name in ddl


class TestStaffMemberConstraints:
    @pytest.mark.parametrize(
        "constraint_name",
        [
            "ck_staff_member_role",
            "ck_staff_member_full_name",
        ],
    )
    def test_required_check_constraints(self, constraint_name):
        constraints = get_check_constraints(StaffMember)

        assert constraint_name in constraints

    def test_role_constraint_matches_enumeration(self):
        constraints = get_check_constraints(StaffMember)

        role_constraint = constraints["ck_staff_member_role"]

        assert str(role_constraint.sqltext) == STAFF_ROLE_CHECK_SQL

    def test_unique_restaurant_membership(self):
        constraints = [
            constraint
            for constraint in StaffMember.__table__.constraints
            if isinstance(constraint, UniqueConstraint)
        ]

        membership_constraint = next(
            constraint
            for constraint in constraints
            if constraint.name == "uq_restaurant_staff"
        )

        assert set(membership_constraint.columns.keys()) == {
            "restaurant_id",
            "user_id",
        }

    def test_membership_lookup_index(self):
        indexes = {index.name: index for index in StaffMember.__table__.indexes}

        assert "ix_staff_members_user_active" in indexes

        index = indexes["ix_staff_members_user_active"]

        assert list(index.columns.keys()) == [
            "user_id",
            "is_active",
        ]

    def test_restaurant_foreign_key(self):
        foreign_keys = StaffMember.__table__.c.restaurant_id.foreign_keys

        assert any(
            foreign_key.target_fullname == "restaurants.id"
            for foreign_key in foreign_keys
        )

    def test_staff_column_count(self):
        assert len(StaffMember.__table__.columns) == 8

    def test_required_fields_not_nullable(self):
        required_fields = [
            "id",
            "restaurant_id",
            "user_id",
            "role",
            "full_name",
            "is_active",
            "created_at",
            "updated_at",
        ]

        for field in required_fields:
            assert StaffMember.__table__.c[field].nullable is False

    def test_postgresql_table_compilation(self):
        ddl = str(
            CreateTable(StaffMember.__table__).compile(dialect=postgresql.dialect())
        )

        assert "ck_staff_member_role" in ddl
        assert "ck_staff_member_full_name" in ddl
        assert "uq_restaurant_staff" in ddl


class TestDatabaseModelIntegrity:
    def test_all_thirty_eight_tables_registered(self):
        expected_tables = {
            "restaurants",
            "staff_members",
            "restaurant_tables",
            "table_sessions",
            "menu_categories",
            "menu_items",
            "orders",
            "order_items",
            "payments",
            "invoices",
            "staff_invitations",
            "staff_audit_events",
            "menu_item_variants",
            "menu_addon_groups",
            "menu_addon_options",
            "menu_item_images",
            "customer_sessions",
            "carts",
            "cart_items",
            "cart_item_addons",
            "order_item_addons",
            "order_status_history",
            "order_counters",
        }

        expected_tables.update(
            {
                "kitchen_stations",
                "kitchen_station_assignments",
                "kitchen_tickets",
                "kitchen_ticket_items",
                "kitchen_ticket_events",
                "kitchen_settings",
                "billing_settings",
                "billing_sequences",
                "bills",
                "bill_orders",
                "bill_events",
                "billing_financial_config",
                "billing_year_sequences",
                "payment_transactions",
                "payment_refunds",
            }
        )

        assert len(Base.metadata.tables) == 38
        assert set(Base.metadata.tables) == expected_tables

    def test_restaurant_primary_key(self):
        assert list(Restaurant.__table__.primary_key.columns.keys()) == ["id"]

    def test_staff_primary_key(self):
        assert list(StaffMember.__table__.primary_key.columns.keys()) == ["id"]
