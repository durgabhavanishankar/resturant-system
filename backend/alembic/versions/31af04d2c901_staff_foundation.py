"""Add staff invitation and audit tables."""
from alembic import op

revision = "31af04d2c901"
down_revision = "2b4a01c9e672"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("CREATE TABLE staff_invitations (\n\tid UUID NOT NULL, \n\trestaurant_id UUID NOT NULL, \n\temail VARCHAR(255) NOT NULL, \n\trole VARCHAR(30) NOT NULL, \n\ttoken_hash VARCHAR(64) NOT NULL, \n\tstatus VARCHAR(20) DEFAULT 'pending' NOT NULL, \n\tinvited_by UUID NOT NULL, \n\taccepted_by UUID, \n\texpires_at TIMESTAMP WITH TIME ZONE NOT NULL, \n\taccepted_at TIMESTAMP WITH TIME ZONE, \n\trevoked_at TIMESTAMP WITH TIME ZONE, \n\tcreated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, \n\tupdated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, \n\tPRIMARY KEY (id), \n\tCONSTRAINT ck_staff_invitation_role CHECK (role IN ('admin','manager','waiter','kitchen','cashier','staff')), \n\tCONSTRAINT ck_staff_invitation_status CHECK (status IN ('pending','accepted','revoked','expired')), \n\tCONSTRAINT ck_staff_invitation_hash CHECK (token_hash ~ '^[0-9a-f]{64}$'), \n\tCONSTRAINT ck_staff_invitation_expiry CHECK (expires_at > created_at), \n\tCONSTRAINT ck_staff_invitation_lifecycle CHECK ((status = 'accepted' AND accepted_by IS NOT NULL AND accepted_at IS NOT NULL AND revoked_at IS NULL) OR (status = 'revoked' AND revoked_at IS NOT NULL AND accepted_by IS NULL AND accepted_at IS NULL) OR (status IN ('pending','expired') AND accepted_by IS NULL AND accepted_at IS NULL AND revoked_at IS NULL)), \n\tFOREIGN KEY(restaurant_id) REFERENCES restaurants (id), \n\tUNIQUE (token_hash)\n)")
    op.execute('CREATE INDEX ix_staff_invitations_restaurant_id ON staff_invitations (restaurant_id)')
    op.execute("CREATE UNIQUE INDEX uq_staff_invitation_pending_email ON staff_invitations (restaurant_id, email) WHERE status = 'pending'")
    op.execute("ALTER TABLE public.staff_invitations ENABLE ROW LEVEL SECURITY")
    op.execute("REVOKE ALL PRIVILEGES ON TABLE public.staff_invitations FROM PUBLIC, anon, authenticated")
    op.execute("CREATE TABLE staff_audit_events (\n\tid UUID NOT NULL, \n\trestaurant_id UUID NOT NULL, \n\tactor_user_id UUID NOT NULL, \n\ttarget_membership_id UUID, \n\tinvitation_id UUID, \n\taction VARCHAR(50) NOT NULL, \n\tprevious_values JSONB, \n\tnew_values JSONB, \n\tcreated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, \n\tPRIMARY KEY (id), \n\tCONSTRAINT ck_staff_audit_action CHECK (action IN ('invited','invitation_revoked','invitation_rotated','invitation_accepted','profile_updated','role_updated','status_updated')), \n\tCONSTRAINT ck_staff_audit_target CHECK (target_membership_id IS NOT NULL OR invitation_id IS NOT NULL), \n\tFOREIGN KEY(restaurant_id) REFERENCES restaurants (id)\n)")
    op.execute('CREATE INDEX ix_staff_audit_restaurant_created ON staff_audit_events (restaurant_id, created_at)')
    op.execute("ALTER TABLE public.staff_audit_events ENABLE ROW LEVEL SECURITY")
    op.execute("REVOKE ALL PRIVILEGES ON TABLE public.staff_audit_events FROM PUBLIC, anon, authenticated")


def downgrade():
    raise RuntimeError("Destructive staff history downgrade is disabled")
