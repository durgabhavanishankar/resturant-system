from enum import StrEnum

from app.db.models import StaffRole


class TablePermission(StrEnum):
    VIEW = "view_tables"
    EDIT = "edit_tables"
    STATUS = "update_table_status"
    ROTATE = "rotate_table_qr"


def has_table_permission(role: StaffRole, permission: TablePermission) -> bool:
    if not isinstance(role, StaffRole) or not isinstance(permission, TablePermission):
        return False
    if role in (StaffRole.owner, StaffRole.admin):
        return True
    if role == StaffRole.manager:
        return permission != TablePermission.ROTATE
    return (
        role in (StaffRole.waiter, StaffRole.cashier)
        and permission == TablePermission.VIEW
    )
