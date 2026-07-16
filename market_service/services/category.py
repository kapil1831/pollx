from fastapi import HTTPException

from repositories.category import CategoryRepository
from schemas.category import CategoryCreate, CategoryPartialUpdate, CategoryUpdate


class CategoryService:
    def __init__(self, category_repo: CategoryRepository):
        self.category_repo = category_repo

    async def list(self):
        return await self.category_repo.list()

    async def get(self, category_id: str):
        category = await self.category_repo.get(category_id)
        if category is None:
            raise HTTPException(404, "Category not found")
        return category

    async def _assert_name_available(self, name: str, exclude_id: str | None = None) -> None:
        existing = await self.category_repo.list()
        for category in existing:
            if exclude_id is not None and category.id == exclude_id:
                continue
            if category.name.lower() == name.lower():
                raise HTTPException(409, "Category name already exists")

    async def create(self, payload: CategoryCreate):
        await self._assert_name_available(payload.name)
        return await self.category_repo.add(self.category_repo.model_type(name=payload.name))

    async def update(self, category_id: str, payload: CategoryUpdate):
        category = await self.get(category_id)
        await self._assert_name_available(payload.name, exclude_id=category_id)
        category.name = payload.name
        return await self.category_repo.update(category)

    async def partial_update(self, category_id: str, payload: CategoryPartialUpdate):
        category = await self.get(category_id)
        if payload.name is not None:
            await self._assert_name_available(payload.name, exclude_id=category_id)
            category.name = payload.name
        return await self.category_repo.update(category)

    async def delete(self, category_id: str) -> None:
        category = await self.get(category_id)
        if await self.category_repo.count_markets_referencing(category_id) > 0:
            raise HTTPException(409, "Category is still referenced by a market")
        await self.category_repo.delete(category_id)
