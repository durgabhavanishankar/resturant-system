from fastapi import APIRouter, Depends

from app.core.security import get_current_user

router = APIRouter(
    prefix="/auth",
    tags=["Authentication"],
)


@router.get("/me")
async def get_my_profile(
    current_user: dict = Depends(get_current_user),
):
    return {
        "status": "success",
        "authenticated": True,
        "user": current_user,
    }
