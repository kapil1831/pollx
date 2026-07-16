from fastapi import APIRouter

from .actions import router as actions_router
from .crud import router as crud_router

router = APIRouter(prefix="/markets", tags=["Markets"])
router.include_router(crud_router)
router.include_router(actions_router)
