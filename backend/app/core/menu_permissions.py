from enum import StrEnum

from app.db.models import StaffRole


class MenuPermission(StrEnum):
    VIEW = "view_menu"
    EDIT = "edit_menu"
    AVAILABILITY = "update_menu_availability"


def has_menu_permission(role: StaffRole, permission: MenuPermission) -> bool:
    if not isinstance(role, StaffRole) or not isinstance(permission, MenuPermission):
        return False
    if role in (StaffRole.owner, StaffRole.admin, StaffRole.manager):
        return True
    if role == StaffRole.kitchen:
        return permission in (MenuPermission.VIEW, MenuPermission.AVAILABILITY)
    return permission == MenuPermission.VIEW
