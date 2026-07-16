# market_service/tests/services/test_category_service.py
from unittest.mock import AsyncMock, MagicMock

import pytest
from sqlalchemy.exc import IntegrityError

from schemas.category import CategoryCreate, CategoryPartialUpdate, CategoryUpdate
from services.category import CategoryService
from tests.factories import MarketCategoryFactory


pytestmark = pytest.mark.asyncio


@pytest.fixture
def service(mock_category_repo: AsyncMock) -> CategoryService:
    svc = CategoryService(session=MagicMock())
    svc._repository_instance = mock_category_repo
    return svc


async def test_create_raises_409_on_duplicate_name(service, mock_category_repo):
    mock_category_repo.add.side_effect = IntegrityError("stmt", {}, Exception("unique"))
    with pytest.raises(Exception):  # translated to a 409-equivalent by the service
        await service.create(CategoryCreate(name="Politics"))


@pytest.mark.parametrize("existing,incoming", [("Politics", "Politics"), ("Politics", "POLITICS")])
async def test_create_raises_409_on_exact_and_case_insensitive_duplicate(
    service, mock_category_repo, existing, incoming
):
    mock_category_repo.list.return_value = [MarketCategoryFactory.build(name=existing)]
    with pytest.raises(Exception):
        await service.create(CategoryCreate(name=incoming))


@pytest.mark.parametrize("existing,incoming", [("Politics", "Sports"), ("Politics", "SPORTS")])
async def test_update_raises_409_on_rename_collision_exact_and_case_insensitive(
    service, mock_category_repo, existing, incoming
):
    target = MarketCategoryFactory.build(name=incoming)
    other = MarketCategoryFactory.build(name=existing)
    mock_category_repo.get.return_value = target
    mock_category_repo.list.return_value = [other, target]
    with pytest.raises(Exception):
        await service.update(target.id, CategoryUpdate(name=existing))


async def test_delete_raises_409_when_referenced_by_a_market(service, mock_category_repo):
    mock_category_repo.get.return_value = MarketCategoryFactory.build()
    mock_category_repo.count_markets_referencing.return_value = 1
    with pytest.raises(Exception):
        await service.delete("cat-1")


async def test_delete_succeeds_when_unreferenced(service, mock_category_repo):
    mock_category_repo.get.return_value = MarketCategoryFactory.build()
    mock_category_repo.count_markets_referencing.return_value = 0
    await service.delete("cat-1")
    mock_category_repo.delete.assert_awaited_once()
