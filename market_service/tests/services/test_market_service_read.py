# market_service/tests/services/test_market_service_read.py
from unittest.mock import AsyncMock

import pytest
from fastapi import HTTPException

from services.market import MarketService
from tests.factories import MarketFactory


pytestmark = pytest.mark.asyncio


@pytest.fixture
def service(mock_market_repo: AsyncMock, mock_event_repo: AsyncMock) -> MarketService:
    return MarketService(market_repo=mock_market_repo, event_repo=mock_event_repo, session=AsyncMock())


async def test_list_markets_no_filters_returns_all(service, mock_market_repo):
    mock_market_repo.list_markets.return_value = [MarketFactory.build(), MarketFactory.build()]

    result = await service.list_markets({})

    assert len(result) == 2


async def test_list_markets_filters_by_status(service, mock_market_repo):
    mock_market_repo.list_markets.return_value = []

    await service.list_markets({"status": "active"})

    mock_market_repo.list_markets.assert_awaited_with({"status": "active"})


async def test_list_markets_filters_by_category_id(service, mock_market_repo):
    mock_market_repo.list_markets.return_value = []

    await service.list_markets({"category_id": "cat-1"})

    mock_market_repo.list_markets.assert_awaited_with({"category_id": "cat-1"})


async def test_list_markets_no_matches_returns_empty_list(service, mock_market_repo):
    mock_market_repo.list_markets.return_value = []

    result = await service.list_markets({"status": "closed"})

    assert result == []


async def test_get_by_id_returns_market_when_found(service, mock_market_repo):
    market = MarketFactory.build()
    mock_market_repo.get.return_value = market

    result = await service.get_by_id(market.id)

    assert result is market


async def test_get_by_id_raises_404_when_missing(service, mock_market_repo):
    mock_market_repo.get.return_value = None

    with pytest.raises(HTTPException) as exc_info:
        await service.get_by_id("missing")
    assert exc_info.value.status_code == 404
