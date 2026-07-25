# market_service/tests/routers/test_events_router.py
from unittest.mock import AsyncMock

import pytest
from fastapi import HTTPException
from httpx import AsyncClient

from dependencies.dependencies import provide_event_service
from main import app
from tests.factories import MarketEventFactory


pytestmark = pytest.mark.asyncio


def _override(mock_service: AsyncMock) -> None:
    app.dependency_overrides[provide_event_service] = lambda: mock_service


async def test_list_events_200(client: AsyncClient, mock_event_service: AsyncMock):
    mock_event_service.list.return_value = [MarketEventFactory.build()]
    _override(mock_event_service)

    resp = await client.get("/market_events/")

    assert resp.status_code == 200
    assert len(resp.json()) == 1


async def test_list_events_filter_by_market_id(client: AsyncClient, mock_event_service: AsyncMock):
    mock_event_service.list.return_value = []
    _override(mock_event_service)

    resp = await client.get("/market_events/", params={"market_id": "m-1"})

    assert resp.status_code == 200
    mock_event_service.list.assert_awaited_with(market_id="m-1", kind=None)


async def test_list_events_filter_by_kind(client: AsyncClient, mock_event_service: AsyncMock):
    mock_event_service.list.return_value = []
    _override(mock_event_service)

    resp = await client.get("/market_events/", params={"kind": "MARKET_CREATED"})

    assert resp.status_code == 200
    mock_event_service.list.assert_awaited_with(market_id=None, kind="MARKET_CREATED")


async def test_list_events_empty(client: AsyncClient, mock_event_service: AsyncMock):
    mock_event_service.list.return_value = []
    _override(mock_event_service)

    resp = await client.get("/market_events/")

    assert resp.status_code == 200
    assert resp.json() == []


async def test_get_event_200(client: AsyncClient, mock_event_service: AsyncMock):
    event = MarketEventFactory.build()
    mock_event_service.get.return_value = event
    _override(mock_event_service)

    resp = await client.get(f"/market_events/{event.id}/")

    assert resp.status_code == 200


async def test_get_event_404(client: AsyncClient, mock_event_service: AsyncMock):
    mock_event_service.get.side_effect = HTTPException(404, "Event not found")
    _override(mock_event_service)

    resp = await client.get("/market_events/missing/")

    assert resp.status_code == 404


async def test_delete_event_204(client: AsyncClient, mock_event_service: AsyncMock):
    mock_event_service.delete.return_value = None
    _override(mock_event_service)

    resp = await client.delete("/market_events/event-1/")

    assert resp.status_code == 204


async def test_delete_event_404(client: AsyncClient, mock_event_service: AsyncMock):
    mock_event_service.delete.side_effect = HTTPException(404, "Event not found")
    _override(mock_event_service)

    resp = await client.delete("/market_events/missing/")

    assert resp.status_code == 404
