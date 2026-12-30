"""Restaurant permissions and tenant isolation tests."""

from dataclasses import FrozenInstanceError
from typing import Annotated
from unittest.mock import AsyncMock, MagicMock
from uuid import UUID

import pytest
from fastapi import Depends, FastAPI, HTTPException
from fastapi.testclient import TestClient
from sqlalchemy.dialects import postgresql
from sqlalchemy.exc import SQLAlchemyError

from app.api.dependencies.restaurant_access import (
    RestaurantAccessContext,
    accessible_restaurant_ids,
    extract_authenticated_user_id,
    get_authenticated_user_id,
    get_restaurant_access,
    require_restaurant_permission,
    resolve_restaurant_access,
)
from app.core.restaurant_permissions import (
    ROLE_PERMISSIONS,
    RestaurantPermission,
    get_role_permissions,
    has_restaurant_permission,
)
from app.core.security import get_current_user
from app.db.models import StaffRole
from app.db.session import get_db

pytestmark = pytest.mark.unit

USER_A = UUID(int=1)
USER_B = UUID(int=2)
RESTAURANT_A = UUID(int=101)
RESTAURANT_B = UUID(int=102)
MEMBERSHIP_A = UUID(int=201)
MEMBERSHIP_B = UUID(int=202)

P = RestaurantPermission

EXPECTED_PERMISSIONS = {
    StaffRole.owner: {
        P.VIEW_RESTAURANT,
        P.UPDATE_RESTAURANT,
        P.VIEW_MEMBERSHIP,
        P.VIEW_SETTINGS,
        P.UPDATE_SETTINGS,
        P.VIEW_OPERATING_HOURS,
        P.UPDATE_OPERATING_HOURS,
        P.UPDATE_STATUS,
    },
    StaffRole.admin: {
        P.VIEW_RESTAURANT,
        P.UPDATE_RESTAURANT,
        P.VIEW_MEMBERSHIP,
        P.VIEW_SETTINGS,
        P.UPDATE_SETTINGS,
        P.VIEW_OPERATING_HOURS,
        P.UPDATE_OPERATING_HOURS,
    },
    StaffRole.manager: {
        P.VIEW_RESTAURANT,
        P.VIEW_MEMBERSHIP,
        P.VIEW_OPERATING_HOURS,
        P.UPDATE_OPERATING_HOURS,
    },
    StaffRole.waiter: {
        P.VIEW_RESTAURANT,
        P.VIEW_MEMBERSHIP,
        P.VIEW_OPERATING_HOURS,
    },
    StaffRole.kitchen: {
        P.VIEW_RESTAURANT,
        P.VIEW_MEMBERSHIP,
        P.VIEW_OPERATING_HOURS,
    },
    StaffRole.cashier: {
        P.VIEW_RESTAURANT,
        P.VIEW_MEMBERSHIP,
        P.VIEW_OPERATING_HOURS,
    },
    StaffRole.staff: {
        P.VIEW_RESTAURANT,
        P.VIEW_MEMBERSHIP,
        P.VIEW_OPERATING_HOURS,
    },
}


def membership_row(
    *,
    user_id=USER_A,
    restaurant_id=RESTAURANT_A,
    membership_id=MEMBERSHIP_A,
    role="owner",
    restaurant_is_active=True,
):
    """Create a simulated database result row."""

    return {
        "membership_id": membership_id,
        "restaurant_id": restaurant_id,
        "user_id": user_id,
        "role": role,
        "restaurant_is_active": restaurant_is_active,
    }


def mock_database(row=None):
    """Create an asynchronous database session mock."""

    db = AsyncMock()
    result = MagicMock()

    result.mappings.return_value.one_or_none.return_value = row

    db.execute.return_value = result

    return db


# ============================================================
# Permission policy
# ============================================================


class TestRestaurantPermissionPolicy:
    @pytest.mark.parametrize("role", list(StaffRole))
    @pytest.mark.parametrize(
        "permission",
        list(RestaurantPermission),
    )
    def test_complete_permission_matrix(
        self,
        role,
        permission,
    ):
        expected = permission in EXPECTED_PERMISSIONS[role]

        assert (
            has_restaurant_permission(
                role,
                permission,
            )
            is expected
        )

    @pytest.mark.parametrize("role", list(StaffRole))
    def test_role_permission_sets(self, role):
        permissions = get_role_permissions(role)

        assert isinstance(permissions, frozenset)

        assert permissions == EXPECTED_PERMISSIONS[role]

    def test_all_roles_are_defined(self):
        assert set(ROLE_PERMISSIONS) == set(StaffRole)

    def test_permission_mapping_is_immutable(self):
        with pytest.raises(TypeError):
            ROLE_PERMISSIONS[StaffRole.staff] = frozenset(RestaurantPermission)

    def test_permission_sets_are_immutable(self):
        permissions = get_role_permissions(StaffRole.staff)

        with pytest.raises(AttributeError):
            permissions.add(P.UPDATE_STATUS)

    @pytest.mark.parametrize(
        "role",
        [
            None,
            "owner",
            "authenticated",
            "superadmin",
            "",
            True,
            1,
        ],
    )
    def test_unknown_roles_are_denied(self, role):
        assert get_role_permissions(role) == frozenset()

        assert not has_restaurant_permission(
            role,
            P.VIEW_RESTAURANT,
        )

    @pytest.mark.parametrize(
        "permission",
        [
            None,
            "restaurant:view",
            "restaurant:delete",
            True,
            1,
        ],
    )
    def test_unknown_permissions_are_denied(
        self,
        permission,
    ):
        assert not has_restaurant_permission(
            StaffRole.owner,
            permission,
        )


# ============================================================
# Authenticated identity
# ============================================================


class TestAuthenticatedIdentity:
    @pytest.mark.parametrize(
        "value",
        [USER_A, str(USER_A)],
    )
    def test_valid_identity(self, value):
        assert extract_authenticated_user_id({"id": value}) == USER_A

    @pytest.mark.parametrize(
        "payload",
        [
            None,
            [],
            "invalid",
            {},
            {"id": None},
            {"id": True},
            {"id": 1},
            {"id": ""},
            {"id": "invalid-uuid"},
            {"user_id": str(USER_A)},
        ],
    )
    def test_invalid_identity(self, payload):
        with pytest.raises(HTTPException) as error:
            extract_authenticated_user_id(payload)

        assert error.value.status_code == 401

        assert error.value.headers == {"WWW-Authenticate": "Bearer"}

    def test_authentication_role_is_not_staff_role(self):
        payload = {
            "id": str(USER_A),
            "role": "authenticated",
            "restaurant_id": str(RESTAURANT_B),
        }

        assert extract_authenticated_user_id(payload) == USER_A

    async def test_authenticated_user_dependency(self):
        result = await get_authenticated_user_id({"id": str(USER_A)})

        assert result == USER_A


# ============================================================
# Authorization context
# ============================================================


class TestRestaurantAccessContext:
    def test_context_is_immutable(self):
        context = RestaurantAccessContext(
            restaurant_id=RESTAURANT_A,
            user_id=USER_A,
            membership_id=MEMBERSHIP_A,
            role=StaffRole.staff,
            restaurant_is_active=True,
        )

        with pytest.raises(FrozenInstanceError):
            context.role = StaffRole.owner

    def test_context_allows_permission(self):
        context = RestaurantAccessContext(
            restaurant_id=RESTAURANT_A,
            user_id=USER_A,
            membership_id=MEMBERSHIP_A,
            role=StaffRole.owner,
            restaurant_is_active=True,
        )

        assert context.allows(P.UPDATE_STATUS)

        assert context.require(P.UPDATE_STATUS) is None

    def test_context_denies_permission(self):
        context = RestaurantAccessContext(
            restaurant_id=RESTAURANT_A,
            user_id=USER_A,
            membership_id=MEMBERSHIP_A,
            role=StaffRole.staff,
            restaurant_is_active=True,
        )

        assert not context.allows(P.UPDATE_STATUS)

        with pytest.raises(HTTPException) as error:
            context.require(P.UPDATE_STATUS)

        assert error.value.status_code == 403


# ============================================================
# Tenant scope query construction
# ============================================================


class TestTenantScopeQueries:
    def test_accessible_restaurant_scope(self):
        statement = accessible_restaurant_ids(USER_A)

        compiled = statement.compile(dialect=postgresql.dialect())

        sql = str(compiled)

        assert "staff_members.restaurant_id" in sql

        assert "staff_members.user_id =" in sql

        assert "staff_members.is_active IS true" in sql

        assert USER_A in compiled.params.values()

        assert USER_B not in compiled.params.values()

    def test_different_users_have_different_scope(self):
        statement_a = accessible_restaurant_ids(USER_A)
        statement_b = accessible_restaurant_ids(USER_B)

        params_a = statement_a.compile().params
        params_b = statement_b.compile().params

        assert USER_A in params_a.values()
        assert USER_B in params_b.values()

        assert params_a != params_b

    @pytest.mark.parametrize(
        "value",
        [None, "invalid", str(USER_A), True, 1],
    )
    def test_invalid_scope_identity(self, value):
        with pytest.raises(ValueError):
            accessible_restaurant_ids(value)


# ============================================================
# Membership lookup and access resolution
# ============================================================


class TestRestaurantAccessResolution:
    @pytest.mark.parametrize("role", list(StaffRole))
    async def test_valid_membership(self, role):
        db = mock_database(membership_row(role=role.value))

        access = await resolve_restaurant_access(
            db=db,
            restaurant_id=RESTAURANT_A,
            user_id=USER_A,
        )

        assert access.restaurant_id == RESTAURANT_A
        assert access.user_id == USER_A
        assert access.membership_id == MEMBERSHIP_A
        assert access.role is role
        assert access.restaurant_is_active is True

        db.execute.assert_awaited_once()

    async def test_membership_query_is_tenant_scoped(self):
        db = mock_database(membership_row())

        await resolve_restaurant_access(
            db=db,
            restaurant_id=RESTAURANT_A,
            user_id=USER_A,
        )

        statement = db.execute.await_args.args[0]

        compiled = statement.compile(dialect=postgresql.dialect())

        sql = str(compiled)

        assert "JOIN restaurants" in sql

        assert "staff_members.restaurant_id =" in sql

        assert "staff_members.user_id =" in sql

        assert "staff_members.is_active IS true" in sql

        assert RESTAURANT_A in compiled.params.values()

        assert USER_A in compiled.params.values()

        assert RESTAURANT_B not in compiled.params.values()

        assert USER_B not in compiled.params.values()

    @pytest.mark.parametrize(
        "restaurant_id,user_id",
        [
            (RESTAURANT_A, USER_B),
            (RESTAURANT_B, USER_A),
            (RESTAURANT_B, USER_B),
            (UUID(int=999), USER_A),
        ],
    )
    async def test_no_matching_membership(
        self,
        restaurant_id,
        user_id,
    ):
        db = mock_database(None)

        with pytest.raises(HTTPException) as error:
            await resolve_restaurant_access(
                db=db,
                restaurant_id=restaurant_id,
                user_id=user_id,
            )

        assert error.value.status_code == 404
        assert error.value.detail == "Restaurant not found."

    async def test_inactive_restaurant_remains_manageable(
        self,
    ):
        db = mock_database(membership_row(restaurant_is_active=False))

        access = await resolve_restaurant_access(
            db=db,
            restaurant_id=RESTAURANT_A,
            user_id=USER_A,
        )

        assert access.restaurant_is_active is False

        assert access.allows(P.UPDATE_STATUS)

    @pytest.mark.parametrize(
        "role",
        ["superadmin", "authenticated", "", None, []],
    )
    async def test_invalid_stored_role(self, role):
        db = mock_database(membership_row(role=role))

        with pytest.raises(HTTPException) as error:
            await resolve_restaurant_access(
                db=db,
                restaurant_id=RESTAURANT_A,
                user_id=USER_A,
            )

        assert error.value.status_code == 403

    async def test_database_failure(self):
        db = mock_database()

        db.execute.side_effect = SQLAlchemyError("Private database information")

        with pytest.raises(HTTPException) as error:
            await resolve_restaurant_access(
                db=db,
                restaurant_id=RESTAURANT_A,
                user_id=USER_A,
            )

        assert error.value.status_code == 503

        assert error.value.detail == ("Restaurant authorization unavailable.")

        assert "Private database" not in error.value.detail

    async def test_invalid_user_id(self):
        db = mock_database()

        with pytest.raises(HTTPException) as error:
            await resolve_restaurant_access(
                db=db,
                restaurant_id=RESTAURANT_A,
                user_id="invalid",
            )

        assert error.value.status_code == 401

        db.execute.assert_not_awaited()

    async def test_invalid_restaurant_id(self):
        db = mock_database()

        with pytest.raises(HTTPException) as error:
            await resolve_restaurant_access(
                db=db,
                restaurant_id="invalid",
                user_id=USER_A,
            )

        assert error.value.status_code == 404

        db.execute.assert_not_awaited()

    async def test_fastapi_access_dependency(self):
        db = mock_database(membership_row())

        access = await get_restaurant_access(
            restaurant_id=RESTAURANT_A,
            user_id=USER_A,
            db=db,
        )

        assert access.role is StaffRole.owner


# ============================================================
# Permission dependency factory
# ============================================================


class TestPermissionDependency:
    @pytest.mark.parametrize(
        "permission",
        [None, "restaurant:view", "invalid", True],
    )
    def test_invalid_permission_factory(self, permission):
        with pytest.raises(ValueError):
            require_restaurant_permission(permission)

    async def test_dependency_allows_owner(self):
        access = RestaurantAccessContext(
            restaurant_id=RESTAURANT_A,
            user_id=USER_A,
            membership_id=MEMBERSHIP_A,
            role=StaffRole.owner,
            restaurant_is_active=True,
        )

        dependency = require_restaurant_permission(P.UPDATE_STATUS)

        assert await dependency(access) is access

    async def test_dependency_denies_staff(self):
        access = RestaurantAccessContext(
            restaurant_id=RESTAURANT_A,
            user_id=USER_A,
            membership_id=MEMBERSHIP_A,
            role=StaffRole.staff,
            restaurant_is_active=True,
        )

        dependency = require_restaurant_permission(P.UPDATE_STATUS)

        with pytest.raises(HTTPException) as error:
            await dependency(access)

        assert error.value.status_code == 403


# ============================================================
# Isolated FastAPI authorization integration
# ============================================================


@pytest.fixture
def authorization_api():
    """Create isolated protected endpoints."""

    app = FastAPI()

    state = {
        "authenticated": True,
        "user_id": USER_A,
        "role": "owner",
        "database_failure": False,
    }

    async def authentication_override():
        if not state["authenticated"]:
            raise HTTPException(
                status_code=401,
                detail="Authentication required.",
                headers={"WWW-Authenticate": "Bearer"},
            )

        return {
            "id": str(state["user_id"]),
            "role": "authenticated",
        }

    async def database_override():
        db = mock_database()

        async def execute(statement):
            if state["database_failure"]:
                raise SQLAlchemyError("Database unavailable")

            params = statement.compile().params
            values = tuple(params.values())

            row = None

            if USER_A in values and RESTAURANT_A in values:
                row = membership_row(role=state["role"])

            elif USER_B in values and RESTAURANT_B in values:
                row = membership_row(
                    user_id=USER_B,
                    restaurant_id=RESTAURANT_B,
                    membership_id=MEMBERSHIP_B,
                    role="owner",
                )

            result = MagicMock()

            result.mappings.return_value.one_or_none.return_value = row

            return result

        db.execute.side_effect = execute

        yield db

    app.dependency_overrides[get_current_user] = authentication_override

    app.dependency_overrides[get_db] = database_override

    @app.get("/restaurants/{restaurant_id}")
    async def view_restaurant(
        access: Annotated[
            RestaurantAccessContext,
            Depends(require_restaurant_permission(P.VIEW_RESTAURANT)),
        ],
    ):
        return {
            "restaurant_id": str(access.restaurant_id),
            "role": access.role.value,
        }

    @app.patch("/restaurants/{restaurant_id}")
    async def update_restaurant(
        access: Annotated[
            RestaurantAccessContext,
            Depends(require_restaurant_permission(P.UPDATE_RESTAURANT)),
        ],
    ):
        return {"authorized": True}

    @app.patch("/restaurants/{restaurant_id}/status")
    async def update_status(
        access: Annotated[
            RestaurantAccessContext,
            Depends(require_restaurant_permission(P.UPDATE_STATUS)),
        ],
    ):
        return {"authorized": True}

    @app.patch("/restaurants/{restaurant_id}/hours")
    async def update_hours(
        access: Annotated[
            RestaurantAccessContext,
            Depends(require_restaurant_permission(P.UPDATE_OPERATING_HOURS)),
        ],
    ):
        return {"authorized": True}

    with TestClient(app) as client:
        yield client, state


class TestFastAPIAuthorization:
    def test_owner_can_view_own_restaurant(
        self,
        authorization_api,
    ):
        client, _ = authorization_api

        response = client.get(f"/restaurants/{RESTAURANT_A}")

        assert response.status_code == 200

        assert response.json() == {
            "restaurant_id": str(RESTAURANT_A),
            "role": "owner",
        }

    def test_cross_tenant_access_is_denied(
        self,
        authorization_api,
    ):
        client, _ = authorization_api

        response = client.get(f"/restaurants/{RESTAURANT_B}")

        assert response.status_code == 404

    def test_second_user_has_independent_scope(
        self,
        authorization_api,
    ):
        client, state = authorization_api

        state["user_id"] = USER_B

        assert client.get(f"/restaurants/{RESTAURANT_B}").status_code == 200

        assert client.get(f"/restaurants/{RESTAURANT_A}").status_code == 404

    def test_missing_authentication(
        self,
        authorization_api,
    ):
        client, state = authorization_api

        state["authenticated"] = False

        assert client.get(f"/restaurants/{RESTAURANT_A}").status_code == 401

    @pytest.mark.parametrize(
        "role,expected",
        [
            ("owner", 200),
            ("admin", 200),
            ("manager", 403),
            ("waiter", 403),
            ("kitchen", 403),
            ("cashier", 403),
            ("staff", 403),
        ],
    )
    def test_profile_update_permissions(
        self,
        authorization_api,
        role,
        expected,
    ):
        client, state = authorization_api

        state["role"] = role

        response = client.patch(f"/restaurants/{RESTAURANT_A}")

        assert response.status_code == expected

    @pytest.mark.parametrize(
        "role,expected",
        [
            ("owner", 200),
            ("admin", 403),
            ("manager", 403),
            ("staff", 403),
        ],
    )
    def test_status_update_permissions(
        self,
        authorization_api,
        role,
        expected,
    ):
        client, state = authorization_api

        state["role"] = role

        response = client.patch(f"/restaurants/{RESTAURANT_A}/status")

        assert response.status_code == expected

    @pytest.mark.parametrize(
        "role,expected",
        [
            ("owner", 200),
            ("admin", 200),
            ("manager", 200),
            ("staff", 403),
        ],
    )
    def test_operating_hours_permissions(
        self,
        authorization_api,
        role,
        expected,
    ):
        client, state = authorization_api

        state["role"] = role

        response = client.patch(f"/restaurants/{RESTAURANT_A}/hours")

        assert response.status_code == expected

    def test_cross_tenant_update(
        self,
        authorization_api,
    ):
        client, _ = authorization_api

        response = client.patch(f"/restaurants/{RESTAURANT_B}")

        assert response.status_code == 404

    def test_client_role_cannot_escalate_privileges(
        self,
        authorization_api,
    ):
        client, state = authorization_api

        state["role"] = "staff"

        response = client.patch(
            f"/restaurants/{RESTAURANT_A}/status",
            params={
                "role": "owner",
                "user_id": str(USER_B),
            },
            headers={
                "X-Role": "owner",
            },
            json={
                "role": "owner",
                "is_active": True,
            },
        )

        assert response.status_code == 403

    def test_invalid_restaurant_uuid(
        self,
        authorization_api,
    ):
        client, _ = authorization_api

        response = client.get("/restaurants/invalid-uuid")

        assert response.status_code == 422

    def test_database_unavailable(
        self,
        authorization_api,
    ):
        client, state = authorization_api

        state["database_failure"] = True

        response = client.get(f"/restaurants/{RESTAURANT_A}")

        assert response.status_code == 503

    def test_unknown_and_inaccessible_are_indistinguishable(
        self,
        authorization_api,
    ):
        client, _ = authorization_api

        inaccessible = client.get(f"/restaurants/{RESTAURANT_B}")

        nonexistent = client.get(f"/restaurants/{UUID(int=999)}")

        assert inaccessible.status_code == 404

        assert nonexistent.status_code == 404

        assert inaccessible.json() == nonexistent.json()
