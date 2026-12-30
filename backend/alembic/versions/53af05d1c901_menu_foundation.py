from alembic import op
import sqlalchemy as sa

revision = "53af05d1c901"
down_revision = "42af04d2c901"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("LOCK TABLE public.menu_categories, public.menu_items IN ACCESS EXCLUSIVE MODE")
    op.add_column('menu_categories', sa.Column('description', sa.Text, nullable=True))
    op.add_column('menu_categories', sa.Column('sort_order', sa.Integer, nullable=False, server_default=sa.text("0")))
    op.add_column('menu_categories', sa.Column('is_active', sa.Boolean, nullable=False, server_default=sa.text("true")))
    op.add_column('menu_categories', sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()))
    op.add_column('menu_categories', sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()))
    op.create_unique_constraint('uq_categories_tenant_id', 'menu_categories', ['restaurant_id', 'id'])
    op.create_unique_constraint('uq_categories_name', 'menu_categories', ['restaurant_id', 'name'])
    op.create_check_constraint('ck_categories_name', 'menu_categories', 'length(btrim(name)) BETWEEN 1 AND 120')
    op.create_check_constraint('ck_categories_sort', 'menu_categories', 'sort_order BETWEEN 0 AND 999999')
    op.create_index("ix_categories_menu_order", 'menu_categories', ['restaurant_id', 'sort_order'])
    op.execute("ALTER TABLE public.menu_categories ENABLE ROW LEVEL SECURITY")
    op.execute("REVOKE ALL PRIVILEGES ON TABLE public.menu_categories FROM PUBLIC, anon, authenticated")
    op.add_column('menu_items', sa.Column('dietary_type', sa.String(20), nullable=False, server_default="unspecified"))
    op.add_column('menu_items', sa.Column('allergen_notes', sa.Text, nullable=True))
    op.add_column('menu_items', sa.Column('sort_order', sa.Integer, nullable=False, server_default=sa.text("0")))
    op.add_column('menu_items', sa.Column('is_active', sa.Boolean, nullable=False, server_default=sa.text("true")))
    op.add_column('menu_items', sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()))
    op.add_column('menu_items', sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()))
    op.create_unique_constraint('uq_items_tenant_id', 'menu_items', ['restaurant_id', 'id'])
    op.create_unique_constraint('uq_items_name', 'menu_items', ['restaurant_id', 'category_id', 'name'])
    op.create_check_constraint('ck_items_name', 'menu_items', 'length(btrim(name)) BETWEEN 1 AND 200')
    op.create_check_constraint('ck_items_sort', 'menu_items', 'sort_order BETWEEN 0 AND 999999')
    op.create_check_constraint('ck_items_price', 'menu_items', 'price >= 0 AND price <= 9999999999.99')
    op.create_check_constraint('ck_items_dietary', 'menu_items', "dietary_type IN ('unspecified','vegetarian','non_vegetarian','vegan','eggetarian')")
    op.drop_constraint("menu_items_category_id_fkey", "menu_items", type_="foreignkey")
    op.create_foreign_key("fk_items_tenant_parent", 'menu_items', 'menu_categories', ["restaurant_id", "category_id"], ["restaurant_id", "id"])
    op.create_index("ix_items_menu_order", 'menu_items', ['restaurant_id', 'category_id', 'sort_order'])
    op.execute("ALTER TABLE public.menu_items ENABLE ROW LEVEL SECURITY")
    op.execute("REVOKE ALL PRIVILEGES ON TABLE public.menu_items FROM PUBLIC, anon, authenticated")
    op.create_table('menu_item_variants',
        sa.Column('id', sa.UUID(), primary_key=True, nullable=False),
        sa.Column('restaurant_id', sa.UUID(), sa.ForeignKey("restaurants.id"), nullable=False),
        sa.Column('menu_item_id', sa.UUID(), nullable=False),
        sa.Column('name', sa.String(120), nullable=False),
        sa.Column('price', sa.Numeric(12, 2), nullable=False),
        sa.Column('is_available', sa.Boolean, nullable=False, server_default=sa.text("true")),
        sa.Column('sort_order', sa.Integer, nullable=False, server_default=sa.text("0")),
        sa.Column('is_active', sa.Boolean, nullable=False, server_default=sa.text("true")),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint('restaurant_id', 'id', name='uq_item_variants_tenant_id'),
        sa.UniqueConstraint('restaurant_id', 'menu_item_id', 'name', name='uq_item_variants_name'),
        sa.CheckConstraint('length(btrim(name)) BETWEEN 1 AND 120', name='ck_item_variants_name'),
        sa.CheckConstraint('sort_order BETWEEN 0 AND 999999', name='ck_item_variants_sort'),
        sa.CheckConstraint('price >= 0 AND price <= 9999999999.99', name='ck_item_variants_price'),
        sa.ForeignKeyConstraint(["restaurant_id", "menu_item_id"], ["menu_items.restaurant_id", "menu_items.id"], name="fk_item_variants_tenant_parent"),
    )
    op.create_index("ix_menu_item_variants_restaurant_id", 'menu_item_variants', ["restaurant_id"])
    op.create_index("ix_item_variants_menu_order", 'menu_item_variants', ['restaurant_id', 'menu_item_id', 'sort_order'])
    op.execute("ALTER TABLE public.menu_item_variants ENABLE ROW LEVEL SECURITY")
    op.execute("REVOKE ALL PRIVILEGES ON TABLE public.menu_item_variants FROM PUBLIC, anon, authenticated")
    op.create_table('menu_addon_groups',
        sa.Column('id', sa.UUID(), primary_key=True, nullable=False),
        sa.Column('restaurant_id', sa.UUID(), sa.ForeignKey("restaurants.id"), nullable=False),
        sa.Column('menu_item_id', sa.UUID(), nullable=False),
        sa.Column('name', sa.String(120), nullable=False),
        sa.Column('min_selections', sa.Integer, nullable=False, server_default=sa.text("0")),
        sa.Column('max_selections', sa.Integer, nullable=False, server_default=sa.text("1")),
        sa.Column('sort_order', sa.Integer, nullable=False, server_default=sa.text("0")),
        sa.Column('is_active', sa.Boolean, nullable=False, server_default=sa.text("true")),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint('restaurant_id', 'id', name='uq_addon_groups_tenant_id'),
        sa.UniqueConstraint('restaurant_id', 'menu_item_id', 'name', name='uq_addon_groups_name'),
        sa.CheckConstraint('length(btrim(name)) BETWEEN 1 AND 120', name='ck_addon_groups_name'),
        sa.CheckConstraint('sort_order BETWEEN 0 AND 999999', name='ck_addon_groups_sort'),
        sa.CheckConstraint('min_selections >= 0 AND max_selections BETWEEN 1 AND 100 AND min_selections <= max_selections', name='ck_addon_groups_selection'),
        sa.ForeignKeyConstraint(["restaurant_id", "menu_item_id"], ["menu_items.restaurant_id", "menu_items.id"], name="fk_addon_groups_tenant_parent"),
    )
    op.create_index("ix_menu_addon_groups_restaurant_id", 'menu_addon_groups', ["restaurant_id"])
    op.create_index("ix_addon_groups_menu_order", 'menu_addon_groups', ['restaurant_id', 'menu_item_id', 'sort_order'])
    op.execute("ALTER TABLE public.menu_addon_groups ENABLE ROW LEVEL SECURITY")
    op.execute("REVOKE ALL PRIVILEGES ON TABLE public.menu_addon_groups FROM PUBLIC, anon, authenticated")
    op.create_table('menu_addon_options',
        sa.Column('id', sa.UUID(), primary_key=True, nullable=False),
        sa.Column('restaurant_id', sa.UUID(), sa.ForeignKey("restaurants.id"), nullable=False),
        sa.Column('group_id', sa.UUID(), nullable=False),
        sa.Column('name', sa.String(120), nullable=False),
        sa.Column('price', sa.Numeric(12, 2), nullable=False, server_default=sa.text("0.00")),
        sa.Column('is_available', sa.Boolean, nullable=False, server_default=sa.text("true")),
        sa.Column('sort_order', sa.Integer, nullable=False, server_default=sa.text("0")),
        sa.Column('is_active', sa.Boolean, nullable=False, server_default=sa.text("true")),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint('restaurant_id', 'id', name='uq_addon_options_tenant_id'),
        sa.UniqueConstraint('restaurant_id', 'group_id', 'name', name='uq_addon_options_name'),
        sa.CheckConstraint('length(btrim(name)) BETWEEN 1 AND 120', name='ck_addon_options_name'),
        sa.CheckConstraint('sort_order BETWEEN 0 AND 999999', name='ck_addon_options_sort'),
        sa.CheckConstraint('price >= 0 AND price <= 9999999999.99', name='ck_addon_options_price'),
        sa.ForeignKeyConstraint(["restaurant_id", "group_id"], ["menu_addon_groups.restaurant_id", "menu_addon_groups.id"], name="fk_addon_options_tenant_parent"),
    )
    op.create_index("ix_menu_addon_options_restaurant_id", 'menu_addon_options', ["restaurant_id"])
    op.create_index("ix_addon_options_menu_order", 'menu_addon_options', ['restaurant_id', 'group_id', 'sort_order'])
    op.execute("ALTER TABLE public.menu_addon_options ENABLE ROW LEVEL SECURITY")
    op.execute("REVOKE ALL PRIVILEGES ON TABLE public.menu_addon_options FROM PUBLIC, anon, authenticated")
    op.create_table('menu_item_images',
        sa.Column('id', sa.UUID(), primary_key=True, nullable=False),
        sa.Column('restaurant_id', sa.UUID(), sa.ForeignKey("restaurants.id"), nullable=False),
        sa.Column('menu_item_id', sa.UUID(), nullable=False),
        sa.Column('storage_path', sa.String(500), nullable=False),
        sa.Column('alt_text', sa.String(200), nullable=True),
        sa.Column('sort_order', sa.Integer, nullable=False, server_default=sa.text("0")),
        sa.Column('is_active', sa.Boolean, nullable=False, server_default=sa.text("true")),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint('restaurant_id', 'id', name='uq_item_images_tenant_id'),
        sa.UniqueConstraint('restaurant_id', 'storage_path', name='uq_item_images_path'),
        sa.CheckConstraint('sort_order BETWEEN 0 AND 999999', name='ck_item_images_sort'),
        sa.CheckConstraint('length(btrim(storage_path)) BETWEEN 1 AND 500', name='ck_item_images_path'),
        sa.ForeignKeyConstraint(["restaurant_id", "menu_item_id"], ["menu_items.restaurant_id", "menu_items.id"], name="fk_item_images_tenant_parent"),
    )
    op.create_index("ix_menu_item_images_restaurant_id", 'menu_item_images', ["restaurant_id"])
    op.create_index("ix_item_images_menu_order", 'menu_item_images', ['restaurant_id', 'menu_item_id', 'sort_order'])
    op.execute("ALTER TABLE public.menu_item_images ENABLE ROW LEVEL SECURITY")
    op.execute("REVOKE ALL PRIVILEGES ON TABLE public.menu_item_images FROM PUBLIC, anon, authenticated")


def downgrade():
    raise RuntimeError("Automatic downgrade disabled; use a reviewed recovery migration.")
