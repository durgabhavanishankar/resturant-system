"""Centralized restaurant authorization policies."""

from enum import StrEnum
from types import MappingProxyType

from app.db.models import StaffRole


class RestaurantPermission(StrEnum):
    """Supported restaurant management permissions."""

    VIEW_RESTAURANT = "restaurant:view"
    UPDATE_RESTAURANT = "restaurant:update"

    VIEW_MEMBERSHIP = "restaurant:membership:view"

    VIEW_SETTINGS = "restaurant:settings:view"
    UPDATE_SETTINGS = "restaurant:settings:update"

    VIEW_OPERATING_HOURS = "restaurant:hours:view"
    UPDATE_OPERATING_HOURS = "restaurant:hours:update"

    UPDATE_STATUS = "restaurant:status:update"


# Permissions available to every active member.

_BASE_PERMISSIONS = frozenset(
    {
        RestaurantPermission.VIEW_RESTAURANT,
        RestaurantPermission.VIEW_MEMBERSHIP,
        RestaurantPermission.VIEW_OPERATING_HOURS,
    }
)

# Managers can maintain operating hours.

_MANAGER_PERMISSIONS = _BASE_PERMISSIONS | {
    RestaurantPermission.UPDATE_OPERATING_HOURS,
}

# Administrators can manage restaurant configuration.

_ADMIN_PERMISSIONS = _MANAGER_PERMISSIONS | {
    RestaurantPermission.UPDATE_RESTAURANT,
    RestaurantPermission.VIEW_SETTINGS,
    RestaurantPermission.UPDATE_SETTINGS,
}

# Owners can additionally activate or deactivate restaurants.

_OWNER_PERMISSIONS = _ADMIN_PERMISSIONS | {
    RestaurantPermission.UPDATE_STATUS,
}

# Immutable role-to-permission mapping.

ROLE_PERMISSIONS = MappingProxyType(
    {
        StaffRole.owner: _OWNER_PERMISSIONS,
        StaffRole.admin: _ADMIN_PERMISSIONS,
        StaffRole.manager: _MANAGER_PERMISSIONS,
        StaffRole.waiter: _BASE_PERMISSIONS,
        StaffRole.kitchen: _BASE_PERMISSIONS,
        StaffRole.cashier: _BASE_PERMISSIONS,
        StaffRole.staff: _BASE_PERMISSIONS,
    }
)


def get_role_permissions(
    role: StaffRole,
) -> frozenset[RestaurantPermission]:
    """Return permissions for a recognized staff role."""

    if not isinstance(role, StaffRole):
        return frozenset()

    return ROLE_PERMISSIONS.get(
        role,
        frozenset(),
    )


def has_restaurant_permission(
    role: StaffRole,
    permission: RestaurantPermission,
) -> bool:
    """Determine whether a role grants a permission."""

    if not isinstance(
        permission,
        RestaurantPermission,
    ):
        return False

    return permission in get_role_permissions(role)
