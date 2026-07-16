# market_service/tests/routers/test_categories_router.py
from unittest.mock import AsyncMock

import pytest
from fastapi import HTTPException
from httpx import AsyncClient

from dependencies.dependencies import provide_category_service
from main import app
from tests.factories import MarketCategoryFactory


pytestmark = pytest.mark.asyncio


def _override(mock_service: AsyncMock) -> None:
    app.dependency_overrides[provide_category_service] = lambda: mock_service


async def test_list_categories_200(client: AsyncClient, mock_category_service: AsyncMock):
    mock_category_service.list.return_value = [MarketCategoryFactory.build()]
    _override(mock_category_service)

    resp = await client.get("/categories/")

    assert resp.status_code == 200
    assert len(resp.json()) == 1


async def test_list_categories_empty(client: AsyncClient, mock_category_service: AsyncMock):
    mock_category_service.list.return_value = []
    _override(mock_category_service)

    resp = await client.get("/categories/")

    assert resp.status_code == 200
    assert resp.json() == []


async def test_get_category_200(client: AsyncClient, mock_category_service: AsyncMock):
    category = MarketCategoryFactory.build()
    mock_category_service.get.return_value = category
    _override(mock_category_service)

    resp = await client.get(f"/categories/{category.id}/")

    assert resp.status_code == 200
    assert resp.json()["id"] == category.id


async def test_get_category_404(client: AsyncClient, mock_category_service: AsyncMock):
    mock_category_service.get.side_effect = HTTPException(404, "Category not found")
    _override(mock_category_service)

    resp = await client.get("/categories/missing/")

    assert resp.status_code == 404


async def test_create_category_201(client: AsyncClient, mock_category_service: AsyncMock):
    category = MarketCategoryFactory.build(name="Politics")
    mock_category_service.create.return_value = category
    _override(mock_category_service)

    resp = await client.post("/categories/", json={"name": "Politics"})

    assert resp.status_code == 201


async def test_create_category_400_blank_name(client: AsyncClient, mock_category_service: AsyncMock):
    _override(mock_category_service)

    resp = await client.post("/categories/", json={"name": "   "})

    assert resp.status_code == 400


async def test_create_category_409_duplicate(client: AsyncClient, mock_category_service: AsyncMock):
    mock_category_service.create.side_effect = HTTPException(409, "Category name already exists")
    _override(mock_category_service)

    resp = await client.post("/categories/", json={"name": "Politics"})

    assert resp.status_code == 409


async def test_put_category_200(client: AsyncClient, mock_category_service: AsyncMock):
    category = MarketCategoryFactory.build(name="Sports")
    mock_category_service.update.return_value = category
    _override(mock_category_service)

    resp = await client.put(f"/categories/{category.id}/", json={"name": "Sports"})

    assert resp.status_code == 200


async def test_put_category_404(client: AsyncClient, mock_category_service: AsyncMock):
    mock_category_service.update.side_effect = HTTPException(404, "Category not found")
    _override(mock_category_service)

    resp = await client.put("/categories/missing/", json={"name": "Sports"})

    assert resp.status_code == 404


async def test_put_category_409_collision(client: AsyncClient, mock_category_service: AsyncMock):
    mock_category_service.update.side_effect = HTTPException(409, "Category name already exists")
    _override(mock_category_service)

    resp = await client.put("/categories/cat-1/", json={"name": "Sports"})

    assert resp.status_code == 409


async def test_put_category_400_missing_name(client: AsyncClient, mock_category_service: AsyncMock):
    _override(mock_category_service)

    resp = await client.put("/categories/cat-1/", json={})

    assert resp.status_code == 400


async def test_patch_category_200(client: AsyncClient, mock_category_service: AsyncMock):
    category = MarketCategoryFactory.build()
    mock_category_service.partial_update.return_value = category
    _override(mock_category_service)

    resp = await client.patch(f"/categories/{category.id}/", json={"name": "New Name"})

    assert resp.status_code == 200


async def test_patch_category_404(client: AsyncClient, mock_category_service: AsyncMock):
    mock_category_service.partial_update.side_effect = HTTPException(404, "Category not found")
    _override(mock_category_service)

    resp = await client.patch("/categories/missing/", json={"name": "New Name"})

    assert resp.status_code == 404


async def test_patch_category_409_name_conflict(client: AsyncClient, mock_category_service: AsyncMock):
    mock_category_service.partial_update.side_effect = HTTPException(
        409, "Category name already exists"
    )
    _override(mock_category_service)

    resp = await client.patch("/categories/cat-1/", json={"name": "Sports"})

    assert resp.status_code == 409


async def test_delete_category_204(client: AsyncClient, mock_category_service: AsyncMock):
    mock_category_service.delete.return_value = None
    _override(mock_category_service)

    resp = await client.delete("/categories/cat-1/")

    assert resp.status_code == 204


async def test_delete_category_404(client: AsyncClient, mock_category_service: AsyncMock):
    mock_category_service.delete.side_effect = HTTPException(404, "Category not found")
    _override(mock_category_service)

    resp = await client.delete("/categories/missing/")

    assert resp.status_code == 404


async def test_delete_category_409_referenced(client: AsyncClient, mock_category_service: AsyncMock):
    mock_category_service.delete.side_effect = HTTPException(
        409, "Category is still referenced by a market"
    )
    _override(mock_category_service)

    resp = await client.delete("/categories/cat-1/")

    assert resp.status_code == 409
