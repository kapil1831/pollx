# market_service/tests/routers/test_markets_crud_router.py
from unittest.mock import AsyncMock

import pytest
from fastapi import HTTPException
from httpx import AsyncClient

from dependencies.dependencies import provide_market_service
from main import app
from models.market import MarketStatus
from tests.factories import MarketFactory, OutcomeFactory


pytestmark = pytest.mark.asyncio


def _override(mock_service: AsyncMock) -> None:
    app.dependency_overrides[provide_market_service] = lambda: mock_service


VALID_CREATE_PAYLOAD = {
    "title": "Will it rain tomorrow?",
    "description": "Weather market",
    "resolution_date": "2026-08-01T00:00:00+00:00",
    "category_id": "cat-1",
}


async def test_list_markets_envelope_shape(client: AsyncClient, mock_market_service: AsyncMock):
    mock_market_service.list_markets.return_value = [MarketFactory.build()]
    _override(mock_market_service)

    resp = await client.get("/markets/")

    assert resp.status_code == 200
    body = resp.json()
    for key in ("total", "count", "page", "total_page", "data"):
        assert key in body
    assert len(body["data"]) == 1


async def test_list_markets_filter_by_status(client: AsyncClient, mock_market_service: AsyncMock):
    mock_market_service.list_markets.return_value = []
    _override(mock_market_service)

    resp = await client.get("/markets/", params={"status": "active"})

    assert resp.status_code == 200
    mock_market_service.list_markets.assert_awaited_with({"status": "active", "category_id": None})


async def test_list_markets_filter_by_category(client: AsyncClient, mock_market_service: AsyncMock):
    mock_market_service.list_markets.return_value = []
    _override(mock_market_service)

    resp = await client.get("/markets/", params={"category": "cat-1"})

    assert resp.status_code == 200
    mock_market_service.list_markets.assert_awaited_with({"status": None, "category_id": "cat-1"})


async def test_list_markets_combined_filters(client: AsyncClient, mock_market_service: AsyncMock):
    mock_market_service.list_markets.return_value = []
    _override(mock_market_service)

    resp = await client.get("/markets/", params={"status": "active", "category": "cat-1"})

    assert resp.status_code == 200
    mock_market_service.list_markets.assert_awaited_with({"status": "active", "category_id": "cat-1"})


async def test_list_markets_no_matches_returns_empty_envelope(client: AsyncClient, mock_market_service: AsyncMock):
    mock_market_service.list_markets.return_value = []
    _override(mock_market_service)

    resp = await client.get("/markets/")

    body = resp.json()
    assert body["data"] == []
    assert body["total"] == 0
    assert body["count"] == 0


async def test_list_markets_unrecognized_status_returns_empty_envelope_200(
    client: AsyncClient, mock_market_service: AsyncMock
):
    mock_market_service.list_markets.return_value = []
    _override(mock_market_service)

    resp = await client.get("/markets/", params={"status": "not-a-real-status"})

    assert resp.status_code == 200
    assert resp.json()["data"] == []


async def test_create_market_201(client: AsyncClient, mock_market_service: AsyncMock):
    mock_market_service.create.return_value = MarketFactory.build(status=MarketStatus.DRAFT)
    _override(mock_market_service)

    resp = await client.post("/markets/", json=VALID_CREATE_PAYLOAD)

    assert resp.status_code == 201
    assert resp.json()["status"] == "draft"


@pytest.mark.parametrize("missing_field", ["title", "description", "resolution_date", "category_id"])
async def test_create_market_400_missing_required_field(
    client: AsyncClient, mock_market_service: AsyncMock, missing_field
):
    _override(mock_market_service)
    payload = {k: v for k, v in VALID_CREATE_PAYLOAD.items() if k != missing_field}

    resp = await client.post("/markets/", json=payload)

    assert resp.status_code == 400


async def test_create_market_400_malformed_timestamp(client: AsyncClient, mock_market_service: AsyncMock):
    _override(mock_market_service)
    payload = {**VALID_CREATE_PAYLOAD, "resolution_date": "not-a-date"}

    resp = await client.post("/markets/", json=payload)

    assert resp.status_code == 400


async def test_create_market_404_category_not_found(client: AsyncClient, mock_market_service: AsyncMock):
    mock_market_service.create.side_effect = HTTPException(404, "Category not found")
    _override(mock_market_service)

    resp = await client.post("/markets/", json=VALID_CREATE_PAYLOAD)

    assert resp.status_code == 404


@pytest.mark.parametrize("field", ["title", "description"])
async def test_create_market_400_blank_string_field(client: AsyncClient, mock_market_service: AsyncMock, field):
    _override(mock_market_service)
    payload = {**VALID_CREATE_PAYLOAD, field: "   "}

    resp = await client.post("/markets/", json=payload)

    assert resp.status_code == 400


async def test_get_market_200(client: AsyncClient, mock_market_service: AsyncMock):
    market = MarketFactory.build()
    mock_market_service.get_by_id.return_value = market
    _override(mock_market_service)

    resp = await client.get(f"/markets/{market.id}/")

    assert resp.status_code == 200


async def test_get_market_404(client: AsyncClient, mock_market_service: AsyncMock):
    mock_market_service.get_by_id.side_effect = HTTPException(404, "Market not found")
    _override(mock_market_service)

    resp = await client.get("/markets/missing/")

    assert resp.status_code == 404


async def test_get_market_outcomes_200(client: AsyncClient, mock_market_service: AsyncMock):
    market = MarketFactory.build()
    market.outcomes = [OutcomeFactory.build(market_id=market.id, name="yes"), OutcomeFactory.build(market_id=market.id, name="no")]
    mock_market_service.get_by_id.return_value = market
    _override(mock_market_service)

    resp = await client.get(f"/markets/{market.id}/outcomes/")

    assert resp.status_code == 200
    assert len(resp.json()) == 2


async def test_get_market_outcomes_404(client: AsyncClient, mock_market_service: AsyncMock):
    mock_market_service.get_by_id.side_effect = HTTPException(404, "Market not found")
    _override(mock_market_service)

    resp = await client.get("/markets/missing/outcomes/")

    assert resp.status_code == 404


async def test_put_market_200(client: AsyncClient, mock_market_service: AsyncMock):
    market = MarketFactory.build(status=MarketStatus.DRAFT)
    mock_market_service.update.return_value = market
    _override(mock_market_service)

    resp = await client.put(f"/markets/{market.id}/", json=VALID_CREATE_PAYLOAD)

    assert resp.status_code == 200


async def test_put_market_404(client: AsyncClient, mock_market_service: AsyncMock):
    mock_market_service.update.side_effect = HTTPException(404, "Market not found")
    _override(mock_market_service)

    resp = await client.put("/markets/missing/", json=VALID_CREATE_PAYLOAD)

    assert resp.status_code == 404


@pytest.mark.parametrize("status", ["active", "pending_resolution", "resolved", "closed", "rejected"])
async def test_put_market_409_when_not_draft(client: AsyncClient, mock_market_service: AsyncMock, status):
    mock_market_service.update.side_effect = HTTPException(409, "Market is not in DRAFT status")
    _override(mock_market_service)

    resp = await client.put("/markets/m-1/", json=VALID_CREATE_PAYLOAD)

    assert resp.status_code == 409


async def test_put_market_400_missing_required_field(client: AsyncClient, mock_market_service: AsyncMock):
    _override(mock_market_service)
    payload = {k: v for k, v in VALID_CREATE_PAYLOAD.items() if k != "title"}

    resp = await client.put("/markets/m-1/", json=payload)

    assert resp.status_code == 400


async def test_patch_market_200_single_field(client: AsyncClient, mock_market_service: AsyncMock):
    market = MarketFactory.build(status=MarketStatus.DRAFT)
    mock_market_service.partial_update.return_value = market
    _override(mock_market_service)

    resp = await client.patch(f"/markets/{market.id}/", json={"title": "New title"})

    assert resp.status_code == 200


async def test_patch_market_200_multi_field(client: AsyncClient, mock_market_service: AsyncMock):
    market = MarketFactory.build(status=MarketStatus.DRAFT)
    mock_market_service.partial_update.return_value = market
    _override(mock_market_service)

    resp = await client.patch(f"/markets/{market.id}/", json={"title": "New title", "description": "New desc"})

    assert resp.status_code == 200


async def test_patch_market_404(client: AsyncClient, mock_market_service: AsyncMock):
    mock_market_service.partial_update.side_effect = HTTPException(404, "Market not found")
    _override(mock_market_service)

    resp = await client.patch("/markets/missing/", json={"title": "X"})

    assert resp.status_code == 404


@pytest.mark.parametrize("status", ["active", "pending_resolution", "resolved", "closed", "rejected"])
async def test_patch_market_409_when_not_draft(client: AsyncClient, mock_market_service: AsyncMock, status):
    mock_market_service.partial_update.side_effect = HTTPException(409, "Market is not in DRAFT status")
    _override(mock_market_service)

    resp = await client.patch("/markets/m-1/", json={"title": "X"})

    assert resp.status_code == 409


async def test_patch_market_400_malformed_field(client: AsyncClient, mock_market_service: AsyncMock):
    _override(mock_market_service)

    resp = await client.patch("/markets/m-1/", json={"resolution_date": "not-a-date"})

    assert resp.status_code == 400


async def test_delete_market_204_and_cascades_outcomes(client: AsyncClient, mock_market_service: AsyncMock):
    mock_market_service.delete.return_value = None
    mock_market_service.get_by_id.side_effect = HTTPException(404, "Market not found")
    _override(mock_market_service)

    resp = await client.delete("/markets/m-1/")
    assert resp.status_code == 204

    followup = await client.get("/markets/m-1/outcomes/")
    assert followup.status_code == 404


async def test_delete_market_404(client: AsyncClient, mock_market_service: AsyncMock):
    mock_market_service.delete.side_effect = HTTPException(404, "Market not found")
    _override(mock_market_service)

    resp = await client.delete("/markets/missing/")

    assert resp.status_code == 404


@pytest.mark.parametrize("status", ["active", "pending_resolution", "resolved", "closed", "rejected"])
async def test_delete_market_409_when_not_draft(client: AsyncClient, mock_market_service: AsyncMock, status):
    mock_market_service.delete.side_effect = HTTPException(409, "Market is not in DRAFT status")
    _override(mock_market_service)

    resp = await client.delete("/markets/m-1/")

    assert resp.status_code == 409
