from app.db.models import StaffRole


def allowed(role: StaffRole, write: bool) -> bool:
    if not isinstance(role, StaffRole):
        return False
    if role in (StaffRole.owner, StaffRole.admin, StaffRole.manager):
        return True
    return not write and role in (StaffRole.kitchen, StaffRole.waiter)
