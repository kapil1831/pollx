from fastapi import APIRouter, status

from dependencies.dependencies import CategoryServiceDep
from schemas.category import CategoryCreate, CategoryPartialUpdate, CategoryRead, CategoryUpdate

router = APIRouter(prefix="/categories", tags=["Categories"])


@router.get("/", response_model=list[CategoryRead])
async def list_categories(svc: CategoryServiceDep):
    return await svc.list()


@router.get("/{category_id}/", response_model=CategoryRead)
async def get_category(category_id: str, svc: CategoryServiceDep):
    return await svc.get(category_id)


@router.post("/", response_model=CategoryRead, status_code=status.HTTP_201_CREATED)
async def create_category(payload: CategoryCreate, svc: CategoryServiceDep):
    return await svc.create(payload)


@router.put("/{category_id}/", response_model=CategoryRead)
async def replace_category(category_id: str, payload: CategoryUpdate, svc: CategoryServiceDep):
    return await svc.update(category_id, payload)


@router.patch("/{category_id}/", response_model=CategoryRead)
async def update_category(
    category_id: str, payload: CategoryPartialUpdate, svc: CategoryServiceDep
):
    return await svc.partial_update(category_id, payload)


@router.delete("/{category_id}/", status_code=status.HTTP_204_NO_CONTENT)
async def delete_category(category_id: str, svc: CategoryServiceDep):
    await svc.delete(category_id)
