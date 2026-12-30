"""Phase 6.1 schema declarations; copied into the frozen migration."""
import uuid

import sqlalchemy as sa


def define(metadata):
    def uid(name='id', **kw):
        return sa.Column(name, sa.Uuid(), **kw)

    def pk():
        return uid(primary_key=True, default=uuid.uuid4)

    def tenant():
        return sa.Column('restaurant_id', sa.Uuid(), sa.ForeignKey('restaurants.id'), nullable=False)

    def ts(name, nullable=False, default=False):
        return sa.Column(name, sa.DateTime(timezone=True), nullable=nullable, server_default=sa.func.now() if default else None)

    def money(name, nullable=False):
        return sa.Column(name, sa.Numeric(14, 2), nullable=nullable)

    def string(name, size, nullable=False):
        return sa.Column(name, sa.String(size), nullable=nullable)

    def fk(name, cols, target, refs):
        return sa.ForeignKeyConstraint(cols, [f'{target}.{c}' for c in refs], name='fk61_'+name)

    def uq(name, *cols):
        return sa.UniqueConstraint(*cols, name='uq61_'+name)

    def ck(name, sql):
        return sa.CheckConstraint(sql, name='ck61_'+name)

    def table(name, *args):
        return sa.Table(name, metadata, *args)

    def parent(name, column, target):
        return fk(name, ['restaurant_id', column], target, ['restaurant_id', 'id'])

    def line_checks(prefix):
        return [ck(prefix+'_qty', 'quantity BETWEEN 1 AND 100'), ck(prefix+'_money', 'base_price >= 0 AND addons_price >= 0 AND unit_price = base_price + addons_price AND subtotal = unit_price * quantity AND subtotal < 1000000000000')]

    # Extra unique keys are required for composite tenant and ancestry FKs.
    extra_keys = {
        'restaurant_tables': [uq('table_tenant', 'restaurant_id', 'id')],
        'table_sessions': [uq('table_session_scope', 'restaurant_id', 'table_id', 'id')],
        'menu_item_variants': [uq('variant_scope', 'restaurant_id', 'menu_item_id', 'id')],
        'menu_addon_groups': [uq('group_scope', 'restaurant_id', 'menu_item_id', 'id')],
        'menu_addon_options': [uq('option_scope', 'restaurant_id', 'group_id', 'id')],
        'orders': [uq('order_tenant', 'restaurant_id', 'id')],
    }
    sessions = table('customer_sessions', pk(), tenant(), uid('table_id', nullable=False), string('session_token_hash', 64), string('status', 20), sa.Column('qr_version', sa.Integer, nullable=False), ts('expires_at'), ts('last_activity_at', default=True), ts('closed_at', True), ts('created_at', default=True), ts('updated_at', default=True), parent('session_table','table_id','restaurant_tables'), uq('session_scope','restaurant_id','table_id','id'), uq('session_token','session_token_hash'), ck('session_hash', "session_token_hash ~ '^[0-9a-f]{64}$'"), ck('session_status', "status IN ('active','expired','closed','revoked')"), ck('session_time', 'expires_at > created_at AND qr_version >= 1 AND (closed_at IS NULL OR closed_at >= created_at)'))
    carts = table('carts', pk(), tenant(), uid('table_id', nullable=False), uid('customer_session_id', nullable=False), string('status',20), string('currency',3), money('subtotal'), sa.Column('version',sa.Integer,nullable=False,server_default='1'), ts('expires_at'), ts('converted_at',True), ts('created_at',default=True), ts('updated_at',default=True), fk('cart_session',['restaurant_id','table_id','customer_session_id'],'customer_sessions',['restaurant_id','table_id','id']), uq('cart_tenant','restaurant_id','id'), uq('cart_scope','restaurant_id','table_id','customer_session_id','id'), ck('cart_status',"status IN ('active','converted','abandoned','expired')"), ck('cart_values',"subtotal >= 0 AND subtotal < 1000000000000 AND version >= 1 AND currency ~ '^[A-Z]{3}$' AND expires_at > created_at AND ((status = 'converted') = (converted_at IS NOT NULL))"))
    sa.Index('ux61_active_cart', carts.c.customer_session_id, unique=True, postgresql_where=sa.text("status = 'active'"))
    items = table('cart_items',pk(),tenant(),uid('cart_id',nullable=False),uid('menu_item_id',nullable=False),uid('variant_id',nullable=True),sa.Column('quantity',sa.Integer,nullable=False),money('base_price'),money('addons_price'),money('unit_price'),money('subtotal'),string('special_instructions',500,True),ts('created_at',default=True),ts('updated_at',default=True),parent('cart_item_cart','cart_id','carts'),parent('cart_item_menu','menu_item_id','menu_items'),fk('cart_variant',['restaurant_id','menu_item_id','variant_id'],'menu_item_variants',['restaurant_id','menu_item_id','id']),uq('cart_line_scope','restaurant_id','menu_item_id','id'),*line_checks('cart_line'))
    def addons(name, line, target, snapshot=False):
        args=[pk(),tenant(),uid(line,nullable=False),uid('menu_item_id',nullable=False),uid('addon_group_id',nullable=False),uid('addon_option_id',nullable=False),money('price'),ts('created_at',default=True),fk(name+'_line',['restaurant_id','menu_item_id',line],target,['restaurant_id','menu_item_id','id']),fk(name+'_group',['restaurant_id','menu_item_id','addon_group_id'],'menu_addon_groups',['restaurant_id','menu_item_id','id']),fk(name+'_option',['restaurant_id','addon_group_id','addon_option_id'],'menu_addon_options',['restaurant_id','group_id','id']),uq(name+'_option',line,'addon_option_id'),ck(name+'_price','price >= 0 AND price < 1000000000000')]
        if snapshot:
            args += [string('group_name_snapshot',200),string('option_name_snapshot',200)]
        return table(name,*args)
    ca=addons('cart_item_addons','cart_item_id','cart_items')
    oa=addons('order_item_addons','order_item_id','order_items',True)
    history=table('order_status_history',pk(),tenant(),uid('order_id',nullable=False),string('previous_status',20,True),string('new_status',20),string('actor_type',20),uid('changed_by',nullable=True),string('reason',500,True),ts('created_at',default=True),parent('history_order','order_id','orders'),ck('history_actor',"actor_type IN ('customer','staff','system')"),ck('history_status',"new_status IN ('pending','accepted','preparing','ready','served','cancelled') AND (previous_status IS NULL OR previous_status IN ('pending','accepted','preparing','ready','served','cancelled'))"))
    counters=table('order_counters',sa.Column('restaurant_id',sa.Uuid(),sa.ForeignKey('restaurants.id'),primary_key=True),sa.Column('business_date',sa.Date,primary_key=True),sa.Column('last_number',sa.BigInteger,nullable=False),ts('updated_at',default=True),ck('counter_positive','last_number > 0'))
    extensions={
        'orders': [uid('table_id',nullable=True),uid('customer_session_id',nullable=True),uid('cart_id',nullable=True),string('order_number',50,True),string('currency',3,True),money('subtotal',True),money('tax_amount',True),money('discount_amount',True),money('service_charge',True),string('idempotency_key',128,True),string('request_fingerprint',64,True),string('cancellation_reason',500,True),ts('placed_at',True),ts('completed_at',True),ts('cancelled_at',True),ts('updated_at',True)],
        'order_items': [uid('restaurant_id',nullable=True),uid('variant_id',nullable=True),string('variant_name_snapshot',200,True),money('base_price',True),money('addons_price',True),money('subtotal',True),string('line_status',20,True),ts('created_at',True),ts('updated_at',True)],
    }
    constraints={
        'orders': [fk('order_cart',['restaurant_id','table_id','customer_session_id','cart_id'],'carts',['restaurant_id','table_id','customer_session_id','id']),fk('order_table_session',['restaurant_id','table_id','session_id'],'table_sessions',['restaurant_id','table_id','id']),uq('order_cart','cart_id'),uq('order_number','restaurant_id','order_number'),uq('order_idempotency','restaurant_id','customer_session_id','idempotency_key'),ck('order_new',"(cart_id IS NULL AND customer_session_id IS NULL AND table_id IS NULL AND order_number IS NULL AND idempotency_key IS NULL) OR (cart_id IS NOT NULL AND customer_session_id IS NOT NULL AND table_id IS NOT NULL AND order_number IS NOT NULL AND idempotency_key IS NOT NULL AND length(btrim(idempotency_key)) > 0 AND request_fingerprint IS NOT NULL AND request_fingerprint ~ '^[0-9a-f]{64}$' AND currency IS NOT NULL AND currency ~ '^[A-Z]{3}$' AND placed_at IS NOT NULL AND subtotal IS NOT NULL AND tax_amount IS NOT NULL AND discount_amount IS NOT NULL AND service_charge IS NOT NULL AND subtotal >= 0 AND tax_amount >= 0 AND discount_amount >= 0 AND service_charge >= 0 AND total_amount >= 0 AND total_amount = subtotal + tax_amount + service_charge - discount_amount)")],
        'order_items': [uq('order_line_scope','restaurant_id','menu_item_id','id'),parent('order_line_order','order_id','orders'),parent('order_line_menu','menu_item_id','menu_items'),fk('order_line_variant',['restaurant_id','menu_item_id','variant_id'],'menu_item_variants',['restaurant_id','menu_item_id','id']),ck('order_line_new',"restaurant_id IS NULL OR (base_price IS NOT NULL AND addons_price IS NOT NULL AND subtotal IS NOT NULL AND quantity BETWEEN 1 AND 100 AND base_price >= 0 AND addons_price >= 0 AND unit_price = base_price + addons_price AND subtotal = unit_price * quantity AND line_status IS NOT NULL AND line_status IN ('pending','preparing','ready','served','cancelled'))")],
    }
    for t, cols in [(sessions,['restaurant_id','table_id']), (carts,['restaurant_id','status']), (items,['cart_id']), (ca,['cart_item_id']), (oa,['order_item_id']), (history,['restaurant_id','order_id','created_at'])]:
        sa.Index('ix61_'+t.name, *[t.c[c] for c in cols])
    return [sessions,carts,items,ca,oa,history,counters], extensions, extra_keys, constraints


from alembic import op  # noqa: E402

revision = '61af06d1c901'
down_revision = '53af05d1c901'
branch_labels = None
depends_on = None


def definitions():
    metadata = sa.MetaData()
    for name, cols in {
        'restaurants': ['id'], 'restaurant_tables': ['id','restaurant_id'],
        'table_sessions': ['id','restaurant_id','table_id'], 'menu_items': ['id','restaurant_id'],
        'menu_item_variants': ['id','restaurant_id','menu_item_id'],
        'menu_addon_groups': ['id','restaurant_id','menu_item_id'],
        'menu_addon_options': ['id','restaurant_id','group_id'],
        'orders': ['id','restaurant_id','session_id'], 'order_items': ['id','order_id','menu_item_id'],
    }.items():
        sa.Table(name, metadata, *[sa.Column(c,sa.Uuid(),primary_key=c=='id') for c in cols])
    return define(metadata)


def add_constraint(table, constraint):
    if isinstance(constraint, sa.UniqueConstraint):
        op.create_unique_constraint(constraint.name, table, list(constraint._pending_colargs))
    elif isinstance(constraint, sa.CheckConstraint):
        op.create_check_constraint(constraint.name, table, constraint.sqltext)
    else:
        refs = [element.target_fullname.split('.') for element in constraint.elements]
        op.create_foreign_key(constraint.name, table, refs[0][0], list(constraint._pending_colargs), [r[1] for r in refs])


def upgrade():
    tables, extensions, keys, constraints = definitions()
    for name, entries in keys.items():
        for entry in entries:
            add_constraint(name, entry)
    for table in tables[:4]:
        table.create(op.get_bind())
    for name, columns in extensions.items():
        for column in columns:
            op.add_column(name, column)
            tables[0].metadata.tables[name].append_column(column._copy())
    op.alter_column('orders','total_amount',type_=sa.Numeric(14,2),existing_type=sa.Numeric(12,2))
    op.alter_column('order_items','unit_price',type_=sa.Numeric(14,2),existing_type=sa.Numeric(12,2))
    for name, entries in constraints.items():
        for entry in entries:
            add_constraint(name, entry)
    for table in tables[4:]:
        table.create(op.get_bind())
    for table in tables:
        op.execute(f'ALTER TABLE public.{table.name} ENABLE ROW LEVEL SECURITY')
        op.execute(f'REVOKE ALL PRIVILEGES ON TABLE public.{table.name} FROM PUBLIC, anon, authenticated')
    op.execute('''CREATE FUNCTION public.phase61_history_guard() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN RAISE EXCEPTION 'Order history is append-only'; END; $$''')
    op.execute('CREATE TRIGGER phase61_history_guard BEFORE UPDATE OR DELETE ON public.order_status_history FOR EACH ROW EXECUTE FUNCTION public.phase61_history_guard()')
    op.execute('''CREATE FUNCTION public.phase61_order_guard() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
      IF OLD.cart_id IS NOT NULL THEN
        IF TG_OP = 'DELETE' THEN RAISE EXCEPTION 'Confirmed order cannot be deleted'; END IF;
        IF (to_jsonb(NEW) - ARRAY['status','updated_at','completed_at','cancelled_at','cancellation_reason']) IS DISTINCT FROM (to_jsonb(OLD) - ARRAY['status','updated_at','completed_at','cancelled_at','cancellation_reason']) THEN RAISE EXCEPTION 'Order snapshot is immutable'; END IF;
      END IF;
      IF TG_OP = 'DELETE' THEN RETURN OLD; END IF; RETURN NEW;
    END; $$''')
    op.execute('CREATE TRIGGER phase61_order_guard BEFORE UPDATE OR DELETE ON public.orders FOR EACH ROW EXECUTE FUNCTION public.phase61_order_guard()')
    op.execute('''CREATE FUNCTION public.phase61_line_guard() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
      IF TG_OP = 'INSERT' THEN
        IF EXISTS (SELECT 1 FROM public.orders WHERE id=NEW.order_id AND cart_id IS NOT NULL) AND NEW.restaurant_id IS NULL THEN RAISE EXCEPTION 'New order line requires tenant'; END IF;
        RETURN NEW;
      END IF;
      IF OLD.restaurant_id IS NOT NULL THEN
        IF TG_OP = 'DELETE' THEN RAISE EXCEPTION 'Order line cannot be deleted'; END IF;
        IF (to_jsonb(NEW) - ARRAY['line_status','updated_at']) IS DISTINCT FROM (to_jsonb(OLD) - ARRAY['line_status','updated_at']) THEN RAISE EXCEPTION 'Order line snapshot is immutable'; END IF;
      END IF;
      IF TG_OP = 'DELETE' THEN RETURN OLD; END IF; RETURN NEW;
    END; $$''')
    op.execute('CREATE TRIGGER phase61_line_guard BEFORE INSERT OR UPDATE OR DELETE ON public.order_items FOR EACH ROW EXECUTE FUNCTION public.phase61_line_guard()')
    op.execute('CREATE TRIGGER phase61_addon_guard BEFORE UPDATE OR DELETE ON public.order_item_addons FOR EACH ROW EXECUTE FUNCTION public.phase61_history_guard()')


def downgrade():
    tables, extensions, keys, constraints = definitions()
    for table in tables:
        op.execute(f"DO $$ BEGIN IF EXISTS (SELECT 1 FROM public.{table.name}) THEN RAISE EXCEPTION 'Phase 6.1 downgrade blocked: {table.name} contains data'; END IF; END $$")
    op.execute("DO $$ BEGIN IF EXISTS (SELECT 1 FROM public.orders WHERE cart_id IS NOT NULL) OR EXISTS (SELECT 1 FROM public.order_items WHERE restaurant_id IS NOT NULL) THEN RAISE EXCEPTION 'Phase 6.1 order data exists'; END IF; END $$")
    for table, trigger in [('orders','order'),('order_items','line'),('order_item_addons','addon'),('order_status_history','history')]:
        op.execute(f'DROP TRIGGER phase61_{trigger}_guard ON public.{table}')
    for name in ('order','line','history'):
        op.execute(f'DROP FUNCTION public.phase61_{name}_guard()')
    for table in reversed(tables[4:]):
        table.drop(op.get_bind())
    for name, entries in reversed(list(constraints.items())):
        for entry in reversed(entries):
            op.drop_constraint(entry.name,name)
    for name, columns in extensions.items():
        for column in reversed(columns):
            op.drop_column(name,column.name)
    for table in reversed(tables[:4]):
        table.drop(op.get_bind())
    op.alter_column('orders','total_amount',type_=sa.Numeric(12,2),existing_type=sa.Numeric(14,2))
    op.alter_column('order_items','unit_price',type_=sa.Numeric(12,2),existing_type=sa.Numeric(14,2))
    for name, entries in keys.items():
        for entry in entries:
            op.drop_constraint(entry.name,name,type_='unique')
