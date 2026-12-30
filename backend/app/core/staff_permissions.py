"""Staff administration policy; deny by default."""

from app.db.models import StaffRole

OPERATIONAL = frozenset(
    {
        StaffRole.manager,
        StaffRole.waiter,
        StaffRole.kitchen,
        StaffRole.cashier,
        StaffRole.staff,
    }
)


def can_view_staff(actor: StaffRole) -> bool:
    return isinstance(actor, StaffRole) and actor in {
        StaffRole.owner,
        StaffRole.admin,
        StaffRole.manager,
    }


def can_manage_role(actor: StaffRole, target: StaffRole) -> bool:
    if not isinstance(actor, StaffRole) or not isinstance(target, StaffRole):
        return False
    return (actor == StaffRole.owner and target != StaffRole.owner) or (
        actor == StaffRole.admin and target in OPERATIONAL
    )


def can_change_role(actor: StaffRole, current: StaffRole, proposed: StaffRole) -> bool:
    return can_manage_role(actor, current) and can_manage_role(actor, proposed)
