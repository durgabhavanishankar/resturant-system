from typing import Annotated
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies.restaurant_access import get_authenticated_user_id
from app.core.menu_permissions import MenuPermission as P
from app.db.models import (
    MenuAddonGroup,
    MenuAddonOption,
    MenuCategory,
    MenuItem,
    MenuItemImage,
    MenuItemVariant,
)
from app.db.session import get_db
from app.schemas.menu import (
    MenuAddonGroupCreate,
    MenuAddonOptionCreate,
    MenuAvailabilityUpdate,
    MenuCategoryCreate,
    MenuVariantCreate,
)
from app.schemas.menu_api import MenuItemCreate, QuoteRequest
from app.services.menu_service import MenuService, payload
from app.services.menu_storage import object_path, storage_request

router = APIRouter(prefix="/api/v1/restaurants/{restaurant_id}/menu", tags=["Menu"])
Db = Annotated[AsyncSession, Depends(get_db)]
Uid = Annotated[UUID, Depends(get_authenticated_user_id)]


def envelope(response, data):
    response.headers["Cache-Control"] = "no-store"
    return {"status": "success", "message": "Menu operation successful", "data": data}


@router.post("/categories", status_code=201)
async def create_category(
    restaurant_id: UUID, body: MenuCategoryCreate, db: Db, uid: Uid, response: Response
):
    s = MenuService(db, uid)
    async with s.transaction(restaurant_id, P.EDIT, True):
        data = await s.save(
            MenuCategory(restaurant_id=restaurant_id, **body.model_dump())
        )
    return envelope(response, data)


@router.get("/categories")
async def list_category(
    restaurant_id: UUID,
    db: Db,
    uid: Uid,
    response: Response,
    page: Annotated[int, Query(ge=1, le=10000)] = 1,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    active: bool | None = True,
):
    s = MenuService(db, uid)
    async with s.transaction(restaurant_id, P.VIEW):
        data = await s.listing(MenuCategory, restaurant_id, page, limit, active)
    return envelope(response, data)


@router.get("/categories/{oid}")
async def get_category(
    restaurant_id: UUID, oid: UUID, db: Db, uid: Uid, response: Response
):
    s = MenuService(db, uid)
    async with s.transaction(restaurant_id, P.VIEW):
        row = await s.target(MenuCategory, restaurant_id, oid)
        data = payload(row)
    return envelope(response, data)


@router.put("/categories/{oid}")
async def update_category(
    restaurant_id: UUID,
    oid: UUID,
    body: MenuCategoryCreate,
    db: Db,
    uid: Uid,
    response: Response,
):
    s = MenuService(db, uid)
    async with s.transaction(restaurant_id, P.EDIT, True):
        row = await s.target(MenuCategory, restaurant_id, oid)
        for key, value in body.model_dump().items():
            setattr(row, key, value)
        data = await s.save(row)
    return envelope(response, data)


@router.delete("/categories/{oid}")
async def deactivate_category(
    restaurant_id: UUID, oid: UUID, db: Db, uid: Uid, response: Response
):
    s = MenuService(db, uid)
    async with s.transaction(restaurant_id, P.EDIT, True):
        row = await s.target(MenuCategory, restaurant_id, oid)
        row.is_active = False
        data = await s.save(row)
    return envelope(response, data)


@router.post("/items", status_code=201)
async def create_item(
    restaurant_id: UUID, body: MenuItemCreate, db: Db, uid: Uid, response: Response
):
    s = MenuService(db, uid)
    async with s.transaction(restaurant_id, P.EDIT, True):
        await s.parent(MenuCategory, restaurant_id, body.category_id)
        data = await s.save(MenuItem(restaurant_id=restaurant_id, **body.model_dump()))
    return envelope(response, data)


@router.get("/items")
async def list_item(
    restaurant_id: UUID,
    db: Db,
    uid: Uid,
    response: Response,
    page: Annotated[int, Query(ge=1, le=10000)] = 1,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    active: bool | None = True,
):
    s = MenuService(db, uid)
    async with s.transaction(restaurant_id, P.VIEW):
        data = await s.listing(MenuItem, restaurant_id, page, limit, active)
    return envelope(response, data)


@router.get("/items/{oid}")
async def get_item(
    restaurant_id: UUID, oid: UUID, db: Db, uid: Uid, response: Response
):
    s = MenuService(db, uid)
    async with s.transaction(restaurant_id, P.VIEW):
        row = await s.target(MenuItem, restaurant_id, oid)
        data = payload(row)
    return envelope(response, data)


@router.put("/items/{oid}")
async def update_item(
    restaurant_id: UUID,
    oid: UUID,
    body: MenuItemCreate,
    db: Db,
    uid: Uid,
    response: Response,
):
    s = MenuService(db, uid)
    async with s.transaction(restaurant_id, P.EDIT, True):
        row = await s.target(MenuItem, restaurant_id, oid)
        await s.parent(MenuCategory, restaurant_id, body.category_id)
        for key, value in body.model_dump().items():
            setattr(row, key, value)
        data = await s.save(row)
    return envelope(response, data)


@router.delete("/items/{oid}")
async def deactivate_item(
    restaurant_id: UUID, oid: UUID, db: Db, uid: Uid, response: Response
):
    s = MenuService(db, uid)
    async with s.transaction(restaurant_id, P.EDIT, True):
        row = await s.target(MenuItem, restaurant_id, oid)
        row.is_active = False
        data = await s.save(row)
    return envelope(response, data)


@router.patch("/items/{oid}/availability")
async def availability_item(
    restaurant_id: UUID,
    oid: UUID,
    body: MenuAvailabilityUpdate,
    db: Db,
    uid: Uid,
    response: Response,
):
    s = MenuService(db, uid)
    async with s.transaction(restaurant_id, P.AVAILABILITY, True):
        row = await s.target(MenuItem, restaurant_id, oid)
        row.is_available = body.is_available
        data = await s.save(row)
    return envelope(response, data)


@router.post("/items/{menu_item_id}/variants", status_code=201)
async def create_variant(
    restaurant_id: UUID,
    menu_item_id: UUID,
    body: MenuVariantCreate,
    db: Db,
    uid: Uid,
    response: Response,
):
    s = MenuService(db, uid)
    async with s.transaction(restaurant_id, P.EDIT, True):
        await s.parent(MenuItem, restaurant_id, menu_item_id)
        data = await s.save(
            MenuItemVariant(
                restaurant_id=restaurant_id,
                menu_item_id=menu_item_id,
                **body.model_dump(),
            )
        )
    return envelope(response, data)


@router.get("/items/{menu_item_id}/variants")
async def list_variant(
    restaurant_id: UUID,
    menu_item_id: UUID,
    db: Db,
    uid: Uid,
    response: Response,
    page: Annotated[int, Query(ge=1, le=10000)] = 1,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    active: bool | None = True,
):
    s = MenuService(db, uid)
    async with s.transaction(restaurant_id, P.VIEW):
        data = await s.listing(
            MenuItemVariant,
            restaurant_id,
            page,
            limit,
            active,
            menu_item_id=menu_item_id,
        )
    return envelope(response, data)


@router.get("/items/{menu_item_id}/variants/{oid}")
async def get_variant(
    restaurant_id: UUID,
    menu_item_id: UUID,
    oid: UUID,
    db: Db,
    uid: Uid,
    response: Response,
):
    s = MenuService(db, uid)
    async with s.transaction(restaurant_id, P.VIEW):
        row = await s.target(MenuItemVariant, restaurant_id, oid)
        if row.menu_item_id != menu_item_id:
            raise HTTPException(404, "Menu resource not found")
        data = payload(row)
    return envelope(response, data)


@router.put("/items/{menu_item_id}/variants/{oid}")
async def update_variant(
    restaurant_id: UUID,
    menu_item_id: UUID,
    oid: UUID,
    body: MenuVariantCreate,
    db: Db,
    uid: Uid,
    response: Response,
):
    s = MenuService(db, uid)
    async with s.transaction(restaurant_id, P.EDIT, True):
        row = await s.target(MenuItemVariant, restaurant_id, oid)
        if row.menu_item_id != menu_item_id:
            raise HTTPException(404, "Menu resource not found")
        await s.parent(MenuItem, restaurant_id, menu_item_id)
        for key, value in body.model_dump().items():
            setattr(row, key, value)
        data = await s.save(row)
    return envelope(response, data)


@router.delete("/items/{menu_item_id}/variants/{oid}")
async def deactivate_variant(
    restaurant_id: UUID,
    menu_item_id: UUID,
    oid: UUID,
    db: Db,
    uid: Uid,
    response: Response,
):
    s = MenuService(db, uid)
    async with s.transaction(restaurant_id, P.EDIT, True):
        row = await s.target(MenuItemVariant, restaurant_id, oid)
        if row.menu_item_id != menu_item_id:
            raise HTTPException(404, "Menu resource not found")
        row.is_active = False
        data = await s.save(row)
    return envelope(response, data)


@router.patch("/items/{menu_item_id}/variants/{oid}/availability")
async def availability_variant(
    restaurant_id: UUID,
    menu_item_id: UUID,
    oid: UUID,
    body: MenuAvailabilityUpdate,
    db: Db,
    uid: Uid,
    response: Response,
):
    s = MenuService(db, uid)
    async with s.transaction(restaurant_id, P.AVAILABILITY, True):
        row = await s.target(MenuItemVariant, restaurant_id, oid)
        if row.menu_item_id != menu_item_id:
            raise HTTPException(404, "Menu resource not found")
        row.is_available = body.is_available
        data = await s.save(row)
    return envelope(response, data)


@router.post("/items/{menu_item_id}/addon-groups", status_code=201)
async def create_group(
    restaurant_id: UUID,
    menu_item_id: UUID,
    body: MenuAddonGroupCreate,
    db: Db,
    uid: Uid,
    response: Response,
):
    s = MenuService(db, uid)
    async with s.transaction(restaurant_id, P.EDIT, True):
        await s.parent(MenuItem, restaurant_id, menu_item_id)
        data = await s.save(
            MenuAddonGroup(
                restaurant_id=restaurant_id,
                menu_item_id=menu_item_id,
                **body.model_dump(),
            )
        )
    return envelope(response, data)


@router.get("/items/{menu_item_id}/addon-groups")
async def list_group(
    restaurant_id: UUID,
    menu_item_id: UUID,
    db: Db,
    uid: Uid,
    response: Response,
    page: Annotated[int, Query(ge=1, le=10000)] = 1,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    active: bool | None = True,
):
    s = MenuService(db, uid)
    async with s.transaction(restaurant_id, P.VIEW):
        data = await s.listing(
            MenuAddonGroup,
            restaurant_id,
            page,
            limit,
            active,
            menu_item_id=menu_item_id,
        )
    return envelope(response, data)


@router.get("/items/{menu_item_id}/addon-groups/{oid}")
async def get_group(
    restaurant_id: UUID,
    menu_item_id: UUID,
    oid: UUID,
    db: Db,
    uid: Uid,
    response: Response,
):
    s = MenuService(db, uid)
    async with s.transaction(restaurant_id, P.VIEW):
        row = await s.target(MenuAddonGroup, restaurant_id, oid)
        if row.menu_item_id != menu_item_id:
            raise HTTPException(404, "Menu resource not found")
        data = payload(row)
    return envelope(response, data)


@router.put("/items/{menu_item_id}/addon-groups/{oid}")
async def update_group(
    restaurant_id: UUID,
    menu_item_id: UUID,
    oid: UUID,
    body: MenuAddonGroupCreate,
    db: Db,
    uid: Uid,
    response: Response,
):
    s = MenuService(db, uid)
    async with s.transaction(restaurant_id, P.EDIT, True):
        row = await s.target(MenuAddonGroup, restaurant_id, oid)
        if row.menu_item_id != menu_item_id:
            raise HTTPException(404, "Menu resource not found")
        await s.parent(MenuItem, restaurant_id, menu_item_id)
        for key, value in body.model_dump().items():
            setattr(row, key, value)
        data = await s.save(row)
    return envelope(response, data)


@router.delete("/items/{menu_item_id}/addon-groups/{oid}")
async def deactivate_group(
    restaurant_id: UUID,
    menu_item_id: UUID,
    oid: UUID,
    db: Db,
    uid: Uid,
    response: Response,
):
    s = MenuService(db, uid)
    async with s.transaction(restaurant_id, P.EDIT, True):
        row = await s.target(MenuAddonGroup, restaurant_id, oid)
        if row.menu_item_id != menu_item_id:
            raise HTTPException(404, "Menu resource not found")
        row.is_active = False
        data = await s.save(row)
    return envelope(response, data)


@router.post("/addon-groups/{group_id}/addon-options", status_code=201)
async def create_option(
    restaurant_id: UUID,
    group_id: UUID,
    body: MenuAddonOptionCreate,
    db: Db,
    uid: Uid,
    response: Response,
):
    s = MenuService(db, uid)
    async with s.transaction(restaurant_id, P.EDIT, True):
        await s.parent(MenuAddonGroup, restaurant_id, group_id)
        data = await s.save(
            MenuAddonOption(
                restaurant_id=restaurant_id, group_id=group_id, **body.model_dump()
            )
        )
    return envelope(response, data)


@router.get("/addon-groups/{group_id}/addon-options")
async def list_option(
    restaurant_id: UUID,
    group_id: UUID,
    db: Db,
    uid: Uid,
    response: Response,
    page: Annotated[int, Query(ge=1, le=10000)] = 1,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    active: bool | None = True,
):
    s = MenuService(db, uid)
    async with s.transaction(restaurant_id, P.VIEW):
        data = await s.listing(
            MenuAddonOption, restaurant_id, page, limit, active, group_id=group_id
        )
    return envelope(response, data)


@router.get("/addon-groups/{group_id}/addon-options/{oid}")
async def get_option(
    restaurant_id: UUID, group_id: UUID, oid: UUID, db: Db, uid: Uid, response: Response
):
    s = MenuService(db, uid)
    async with s.transaction(restaurant_id, P.VIEW):
        row = await s.target(MenuAddonOption, restaurant_id, oid)
        if row.group_id != group_id:
            raise HTTPException(404, "Menu resource not found")
        data = payload(row)
    return envelope(response, data)


@router.put("/addon-groups/{group_id}/addon-options/{oid}")
async def update_option(
    restaurant_id: UUID,
    group_id: UUID,
    oid: UUID,
    body: MenuAddonOptionCreate,
    db: Db,
    uid: Uid,
    response: Response,
):
    s = MenuService(db, uid)
    async with s.transaction(restaurant_id, P.EDIT, True):
        row = await s.target(MenuAddonOption, restaurant_id, oid)
        if row.group_id != group_id:
            raise HTTPException(404, "Menu resource not found")
        await s.parent(MenuAddonGroup, restaurant_id, group_id)
        for key, value in body.model_dump().items():
            setattr(row, key, value)
        data = await s.save(row)
    return envelope(response, data)


@router.delete("/addon-groups/{group_id}/addon-options/{oid}")
async def deactivate_option(
    restaurant_id: UUID, group_id: UUID, oid: UUID, db: Db, uid: Uid, response: Response
):
    s = MenuService(db, uid)
    async with s.transaction(restaurant_id, P.EDIT, True):
        row = await s.target(MenuAddonOption, restaurant_id, oid)
        if row.group_id != group_id:
            raise HTTPException(404, "Menu resource not found")
        row.is_active = False
        data = await s.save(row)
    return envelope(response, data)


@router.patch("/addon-groups/{group_id}/addon-options/{oid}/availability")
async def availability_option(
    restaurant_id: UUID,
    group_id: UUID,
    oid: UUID,
    body: MenuAvailabilityUpdate,
    db: Db,
    uid: Uid,
    response: Response,
):
    s = MenuService(db, uid)
    async with s.transaction(restaurant_id, P.AVAILABILITY, True):
        row = await s.target(MenuAddonOption, restaurant_id, oid)
        if row.group_id != group_id:
            raise HTTPException(404, "Menu resource not found")
        row.is_available = body.is_available
        data = await s.save(row)
    return envelope(response, data)


@router.post("/items/{oid}/quote")
async def quote(
    restaurant_id: UUID,
    oid: UUID,
    body: QuoteRequest,
    db: Db,
    uid: Uid,
    response: Response,
):
    s = MenuService(db, uid)
    async with s.transaction(restaurant_id, P.VIEW):
        data = await s.quote(restaurant_id, oid, body)
    return envelope(response, data)


# Image operations use server-generated tenant-scoped object paths.


@router.post("/items/{menu_item_id}/images", status_code=201)
async def upload_image(
    restaurant_id: UUID,
    menu_item_id: UUID,
    request: Request,
    db: Db,
    uid: Uid,
    response: Response,
):
    s = MenuService(db, uid)
    async with s.transaction(restaurant_id, P.EDIT, True):
        await s.parent(MenuItem, restaurant_id, menu_item_id)
        content_type = request.headers.get("content-type", "")
        formats = {
            "image/jpeg": ("jpg", b"\xff\xd8\xff"),
            "image/png": ("png", b"\x89PNG\r\n\x1a\n"),
        }
        if content_type not in formats:
            raise HTTPException(415, "Only JPEG and PNG are supported")
        ext, magic = formats[content_type]
        content = bytearray()
        async for chunk in request.stream():
            if len(content) + len(chunk) > 5 * 1024 * 1024:
                raise HTTPException(413, "Image exceeds 5 MiB")
            content.extend(chunk)
        if not content.startswith(magic):
            raise HTTPException(422, "Invalid image signature")
        path = f"{restaurant_id}/{menu_item_id}/{uuid4()}.{ext}"
        data = await s.save(
            MenuItemImage(
                restaurant_id=restaurant_id,
                menu_item_id=menu_item_id,
                storage_path=path,
            )
        )
        await storage_request(
            "POST",
            object_path(path),
            content=bytes(content),
            headers={"Content-Type": content_type, "x-upsert": "false"},
        )
    return envelope(response, data)


@router.get("/items/{menu_item_id}/images")
async def list_images(
    restaurant_id: UUID,
    menu_item_id: UUID,
    db: Db,
    uid: Uid,
    response: Response,
    page: Annotated[int, Query(ge=1, le=10000)] = 1,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
):
    s = MenuService(db, uid)
    async with s.transaction(restaurant_id, P.VIEW):
        await s.target(MenuItem, restaurant_id, menu_item_id)
        data = await s.listing(
            MenuItemImage, restaurant_id, page, limit, True, menu_item_id=menu_item_id
        )
    return envelope(response, data)


@router.get("/items/{menu_item_id}/images/{oid}/content")
async def image_content(
    restaurant_id: UUID, menu_item_id: UUID, oid: UUID, db: Db, uid: Uid
):
    s = MenuService(db, uid)
    async with s.transaction(restaurant_id, P.VIEW):
        row = await s.target(MenuItemImage, restaurant_id, oid)
        if (
            row.menu_item_id != menu_item_id
            or not row.is_active
            or not row.storage_path.startswith(f"{restaurant_id}/{menu_item_id}/")
        ):
            raise HTTPException(404, "Image not found")
        result = await storage_request(
            "GET",
            object_path(row.storage_path).replace(
                "object/", "object/authenticated/", 1
            ),
        )
        mime = "image/png" if row.storage_path.endswith(".png") else "image/jpeg"
        return Response(
            result.content,
            media_type=mime,
            headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"},
        )


@router.delete("/items/{menu_item_id}/images/{oid}")
async def deactivate_image(
    restaurant_id: UUID,
    menu_item_id: UUID,
    oid: UUID,
    db: Db,
    uid: Uid,
    response: Response,
):
    s = MenuService(db, uid)
    async with s.transaction(restaurant_id, P.EDIT, True):
        row = await s.target(MenuItemImage, restaurant_id, oid)
        if row.menu_item_id != menu_item_id:
            raise HTTPException(404, "Image not found")
        row.is_active = False
        data = await s.save(row)
    return envelope(response, data)
