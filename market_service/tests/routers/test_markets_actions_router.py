# market_service/tests/routers/test_markets_actions_router.py
from unittest.mock import AsyncMock

import pytest
from fastapi import HTTPException
from httpx import AsyncClient

from dependencies.dependencies import provide_market_service
from main import app
from models.market import MarketStatus
from tests.factories import MarketFactory


pytestmark = pytest.mark.asyncio

NON_DRAFT = ["active", "pending_resolution", "resolved", "closed", "rejected"]
NON_ACTIVE_OR_PENDING = ["draft", "resolved", "closed", "rejected"]
NON_PENDING = ["draft", "active", "resolved", "closed", "rejected"]


def _override(mock_service: AsyncMock) -> None:
    app.dependency_overrides[provide_market_service] = lambda: mock_service


async def test_approve_200(client: AsyncClient, mock_market_service: AsyncMock):
    mock_market_service.approve.return_value = MarketFactory.build(status=MarketStatus.ACTIVE)
    _override(mock_market_service)

    resp = await client.post("/markets/m-1/approve/")

    assert resp.status_code == 200
    assert resp.json()["status"] == "active"


async def test_approve_404(client: AsyncClient, mock_market_service: AsyncMock):
    mock_market_service.approve.side_effect = HTTPException(404, "Market not found")
    _override(mock_market_service)

    resp = await client.post("/markets/missing/approve/")

    assert resp.status_code == 404


@pytest.mark.parametrize("status", NON_DRAFT)
async def test_approve_409(client: AsyncClient, mock_market_service: AsyncMock, status):
    mock_market_service.approve.side_effect = HTTPException(409, "Market is not in DRAFT status")
    _override(mock_market_service)

    resp = await client.post("/markets/m-1/approve/")

    assert resp.status_code == 409


@pytest.mark.parametrize("status", ["active", "pending_resolution"])
async def test_close_200(client: AsyncClient, mock_market_service: AsyncMock, status):
    mock_market_service.close.return_value = MarketFactory.build(status=MarketStatus.CLOSED)
    _override(mock_market_service)

    resp = await client.post("/markets/m-1/close/")

    assert resp.status_code == 200
    assert resp.json()["status"] == "closed"


async def test_close_404(client: AsyncClient, mock_market_service: AsyncMock):
    mock_market_service.close.side_effect = HTTPException(404, "Market not found")
    _override(mock_market_service)

    resp = await client.post("/markets/missing/close/")

    assert resp.status_code == 404


@pytest.mark.parametrize("status", NON_ACTIVE_OR_PENDING)
async def test_close_409(client: AsyncClient, mock_market_service: AsyncMock, status):
    mock_market_service.close.side_effect = HTTPException(
        409, "Market is not in ACTIVE or PENDING_RESOLUTION status"
    )
    _override(mock_market_service)

    resp = await client.post("/markets/m-1/close/")

    assert resp.status_code == 409


async def test_resolve_200(client: AsyncClient, mock_market_service: AsyncMock):
    resolved = MarketFactory.build(status=MarketStatus.RESOLVED)
    resolved.resolution_outcome_id = "outcome-1"
    mock_market_service.resolve.return_value = resolved
    _override(mock_market_service)

    resp = await client.post("/markets/m-1/resolve/", json={"outcome_id": "outcome-1"})

    assert resp.status_code == 200
    assert resp.json()["resolution_outcome_id"] == "outcome-1"


async def test_resolve_404_market_missing(client: AsyncClient, mock_market_service: AsyncMock):
    mock_market_service.resolve.side_effect = HTTPException(404, "Market not found")
    _override(mock_market_service)

    resp = await client.post("/markets/missing/resolve/", json={"outcome_id": "outcome-1"})

    assert resp.status_code == 404


@pytest.mark.parametrize("status", NON_PENDING)
async def test_resolve_409(client: AsyncClient, mock_market_service: AsyncMock, status):
    mock_market_service.resolve.side_effect = HTTPException(
        409, "Market is not in PENDING_RESOLUTION status"
    )
    _override(mock_market_service)

    resp = await client.post("/markets/m-1/resolve/", json={"outcome_id": "outcome-1"})

    assert resp.status_code == 409


async def test_resolve_400_missing_outcome_id(client: AsyncClient, mock_market_service: AsyncMock):
    _override(mock_market_service)

    resp = await client.post("/markets/m-1/resolve/", json={})

    assert resp.status_code == 400


async def test_resolve_400_outcome_belongs_to_different_market(client: AsyncClient, mock_market_service: AsyncMock):
    mock_market_service.resolve.side_effect = HTTPException(400, "outcome_id does not belong to this market")
    _override(mock_market_service)

    resp = await client.post("/markets/m-1/resolve/", json={"outcome_id": "other-market-outcome"})

    assert resp.status_code == 400


async def test_resolve_400_outcome_does_not_exist(client: AsyncClient, mock_market_service: AsyncMock):
    mock_market_service.resolve.side_effect = HTTPException(400, "outcome_id does not belong to this market")
    _override(mock_market_service)

    resp = await client.post("/markets/m-1/resolve/", json={"outcome_id": "does-not-exist"})

    assert resp.status_code == 400
