import hashlib
import secrets
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import delete, func, select

from app.core.table_qr import valid_table_qr_token
from app.db.models import (
    Cart,
    CartItem,
    CartItemAddon,
    CustomerSession,
    MenuAddonGroup,
    MenuAddonOption,
    MenuCategory,
    MenuItem,
    MenuItemVariant,
    Restaurant,
    RestaurantTable,
)

TTL = timedelta(hours=4)
MAX_LINES = 100
LIMIT = Decimal("1000000000000")


def now():
    return datetime.now(timezone.utc)


def digest(token):
    return hashlib.sha256(token.encode("ascii")).hexdigest()


def fail(status, message):
    raise HTTPException(status, message)


def money(base, extras, quantity):
    unit = base + extras
    subtotal = unit * quantity
    if min(base, extras) < 0 or not 1 <= quantity <= 100 or subtotal >= LIMIT:
        fail(422, "Invalid line amount")
    return dict(
        base_price=base, addons_price=extras, unit_price=unit, subtotal=subtotal
    )


async def scope(db, table_id=None, qr=None):
    q = (
        select(RestaurantTable, Restaurant)
        .join(Restaurant, Restaurant.id == RestaurantTable.restaurant_id)
        .where(RestaurantTable.is_active.is_(True), Restaurant.is_active.is_(True))
    )
    q = (
        q.where(RestaurantTable.id == table_id)
        if table_id
        else q.where(RestaurantTable.qr_token == qr)
    )
    return (
        await db.execute(q.with_for_update(read=True, of=[RestaurantTable, Restaurant]))
    ).one_or_none()


async def start(db, qr):
    if not valid_table_qr_token(qr):
        fail(404, "Table unavailable")
    row = await scope(db, qr=qr)
    if not row:
        fail(404, "Table unavailable")
    table, restaurant = row
    token = secrets.token_urlsafe(32)
    expiry = now() + TTL
    session = CustomerSession(
        id=uuid4(),
        restaurant_id=restaurant.id,
        table_id=table.id,
        session_token_hash=digest(token),
        status="active",
        qr_version=table.qr_version,
        expires_at=expiry,
    )
    db.add(session)
    await db.flush()
    cart = await create_cart(db, session, restaurant.currency)
    return {"session_token": token, "expires_at": expiry, "cart": await view(db, cart)}


async def authenticate(db, authorization):
    if not authorization or not authorization.startswith("Bearer "):
        fail(401, "Invalid customer session")
    token = authorization[7:]
    if not valid_table_qr_token(token):
        fail(401, "Invalid customer session")
    session = await db.scalar(
        select(CustomerSession)
        .where(CustomerSession.session_token_hash == digest(token))
        .with_for_update()
    )
    if not session or session.status != "active" or session.expires_at <= now():
        fail(401, "Invalid customer session")
    row = await scope(db, table_id=session.table_id)
    if (
        not row
        or row[0].restaurant_id != session.restaurant_id
        or row[0].qr_version != session.qr_version
    ):
        fail(401, "Invalid customer session")
    session.last_activity_at = session.updated_at = now()
    return session, row[1]


async def create_cart(db, session, currency):
    cart = Cart(
        id=uuid4(),
        restaurant_id=session.restaurant_id,
        table_id=session.table_id,
        customer_session_id=session.id,
        status="active",
        currency=currency,
        subtotal=Decimal("0.00"),
        version=1,
        expires_at=session.expires_at,
    )
    db.add(cart)
    await db.flush()
    return cart


async def active_cart(db, session, currency, create=False):
    cart = await db.scalar(
        select(Cart)
        .where(
            Cart.customer_session_id == session.id,
            Cart.restaurant_id == session.restaurant_id,
            Cart.table_id == session.table_id,
            Cart.status == "active",
        )
        .with_for_update()
    )
    if cart and cart.expires_at <= now():
        cart.status = "expired"
        cart.updated_at = now()
        await db.flush()
        cart = None
    if cart is None:
        if not create:
            fail(404, "No active cart")
        cart = await create_cart(db, session, currency)
    return cart


def check_version(cart, version):
    if cart.version != version:
        fail(409, "Cart version conflict; reload cart")


async def price(db, rid, item_id, variant_id, options, quantity):
    item = await db.scalar(
        select(MenuItem)
        .join(
            MenuCategory,
            (MenuCategory.id == MenuItem.category_id)
            & (MenuCategory.restaurant_id == MenuItem.restaurant_id),
        )
        .where(
            MenuItem.id == item_id,
            MenuItem.restaurant_id == rid,
            MenuItem.is_active.is_(True),
            MenuItem.is_available.is_(True),
            MenuCategory.is_active.is_(True),
        )
        .with_for_update(read=True)
    )
    if not item:
        fail(404, "Item unavailable")
    base = item.price
    if variant_id:
        variant = await db.scalar(
            select(MenuItemVariant)
            .where(
                MenuItemVariant.id == variant_id,
                MenuItemVariant.restaurant_id == rid,
                MenuItemVariant.menu_item_id == item_id,
                MenuItemVariant.is_active.is_(True),
                MenuItemVariant.is_available.is_(True),
            )
            .with_for_update(read=True)
        )
        if not variant:
            fail(422, "Invalid variant")
        base = variant.price
    groups = (
        await db.scalars(
            select(MenuAddonGroup)
            .where(
                MenuAddonGroup.restaurant_id == rid,
                MenuAddonGroup.menu_item_id == item_id,
                MenuAddonGroup.is_active.is_(True),
            )
            .with_for_update(read=True)
        )
    ).all()
    counts = {g.id: 0 for g in groups}
    selected = (
        (
            await db.scalars(
                select(MenuAddonOption)
                .where(
                    MenuAddonOption.restaurant_id == rid,
                    MenuAddonOption.id.in_(options),
                    MenuAddonOption.is_active.is_(True),
                    MenuAddonOption.is_available.is_(True),
                )
                .with_for_update(read=True)
            )
        ).all()
        if options
        else []
    )
    if len(selected) != len(options):
        fail(422, "Invalid options")
    for option in selected:
        if option.group_id not in counts:
            fail(422, "Invalid option ancestry")
        counts[option.group_id] += 1
    if any(not g.min_selections <= counts[g.id] <= g.max_selections for g in groups):
        fail(422, "Invalid selection count")
    return money(
        base, sum((o.price for o in selected), Decimal("0.00")), quantity
    ), selected


async def lines(db, cart):
    return (
        await db.scalars(
            select(CartItem)
            .where(
                CartItem.cart_id == cart.id,
                CartItem.restaurant_id == cart.restaurant_id,
            )
            .order_by(CartItem.created_at, CartItem.id)
        )
    ).all()


async def addons(db, cart, line):
    return (
        await db.scalars(
            select(CartItemAddon).where(
                CartItemAddon.cart_item_id == line.id,
                CartItemAddon.restaurant_id == cart.restaurant_id,
            )
        )
    ).all()


async def view(db, cart):
    items = []
    for line in await lines(db, cart):
        items.append(
            {
                "id": line.id,
                "menu_item_id": line.menu_item_id,
                "variant_id": line.variant_id,
                "quantity": line.quantity,
                "special_instructions": line.special_instructions,
                **{
                    k: str(getattr(line, k))
                    for k in ("base_price", "addons_price", "unit_price", "subtotal")
                },
                "addons": [
                    {
                        "option_id": a.addon_option_id,
                        "group_id": a.addon_group_id,
                        "price": str(a.price),
                    }
                    for a in await addons(db, cart, line)
                ],
            }
        )
    return {
        "id": cart.id,
        "status": cart.status,
        "currency": cart.currency,
        "version": cart.version,
        "subtotal": str(cart.subtotal),
        "expires_at": cart.expires_at,
        "items": items,
    }


async def recalculate(db, cart):
    await db.flush()
    total = await db.scalar(
        select(func.coalesce(func.sum(CartItem.subtotal), 0)).where(
            CartItem.cart_id == cart.id, CartItem.restaurant_id == cart.restaurant_id
        )
    )
    if total >= LIMIT or cart.version >= 2147483647:
        fail(409, "Cart limit reached")
    cart.subtotal = total
    cart.version += 1
    cart.updated_at = now()
    await db.flush()
    return await view(db, cart)


async def add(db, cart, body):
    check_version(cart, body.version)
    if len(await lines(db, cart)) >= MAX_LINES:
        fail(422, "Cart line limit reached")
    values, selected = await price(
        db,
        cart.restaurant_id,
        body.menu_item_id,
        body.variant_id,
        body.option_ids,
        body.quantity,
    )
    line = CartItem(
        id=uuid4(),
        restaurant_id=cart.restaurant_id,
        cart_id=cart.id,
        menu_item_id=body.menu_item_id,
        variant_id=body.variant_id,
        quantity=body.quantity,
        special_instructions=body.special_instructions,
        **values,
    )
    db.add(line)
    await db.flush()
    for option in selected:
        db.add(
            CartItemAddon(
                id=uuid4(),
                restaurant_id=cart.restaurant_id,
                cart_item_id=line.id,
                menu_item_id=line.menu_item_id,
                addon_group_id=option.group_id,
                addon_option_id=option.id,
                price=option.price,
            )
        )
    return await recalculate(db, cart)


async def get_line(db, cart, line_id):
    line = await db.scalar(
        select(CartItem).where(
            CartItem.id == line_id,
            CartItem.cart_id == cart.id,
            CartItem.restaurant_id == cart.restaurant_id,
        )
    )
    if not line:
        fail(404, "Cart item not found")
    return line


async def quantity(db, cart, line_id, body):
    check_version(cart, body.version)
    line = await get_line(db, cart, line_id)
    existing = await addons(db, cart, line)
    values, selected = await price(
        db,
        cart.restaurant_id,
        line.menu_item_id,
        line.variant_id,
        [a.addon_option_id for a in existing],
        body.quantity,
    )
    for k, v in values.items():
        setattr(line, k, v)
    line.quantity = body.quantity
    line.updated_at = now()
    prices = {o.id: o.price for o in selected}
    for a in existing:
        a.price = prices[a.addon_option_id]
    return await recalculate(db, cart)


async def remove_line(db, cart, line):
    await db.execute(
        delete(CartItemAddon).where(
            CartItemAddon.cart_item_id == line.id,
            CartItemAddon.restaurant_id == cart.restaurant_id,
        )
    )
    await db.delete(line)


async def remove(db, cart, line_id, version):
    check_version(cart, version)
    await remove_line(db, cart, await get_line(db, cart, line_id))
    return await recalculate(db, cart)


async def clear(db, cart, version):
    check_version(cart, version)
    for line in await lines(db, cart):
        await remove_line(db, cart, line)
    return await recalculate(db, cart)
