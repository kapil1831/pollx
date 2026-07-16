# market_service/tests/services/test_market_service_write.py
from unittest.mock import AsyncMock

import pytest
from fastapi import HTTPException

from models.market import MarketStatus
from schemas.market import MarketPartialUpdate, MarketUpdate
from services.market import MarketService
from tests.factories import MarketFactory


pytestmark = pytest.mark.asyncio

NON_DRAFT_STATUSES = [s for s in MarketStatus if s != MarketStatus.DRAFT]


@pytest.fixture
def service(mock_market_repo: AsyncMock, mock_event_repo: AsyncMock) -> MarketService:
    return MarketService(market_repo=mock_market_repo, event_repo=mock_event_repo, session=AsyncMock())


def _update_payload(**overrides) -> MarketUpdate:
    from datetime import datetime, timedelta, timezone

    defaults = dict(
        title="New title", description="new desc",
        resolution_date=datetime.now(timezone.utc) + timedelta(days=7), category_id="cat-1",
    )
    defaults.update(overrides)
    return MarketUpdate(**defaults)


async def test_update_succeeds_when_draft(service, mock_market_repo):
    market = MarketFactory.build(status=MarketStatus.DRAFT)
    mock_market_repo.get.return_value = market

    result = await service.update(market.id, _update_payload(title="Updated"))

    assert result.title == "Updated"


@pytest.mark.parametrize("status", NON_DRAFT_STATUSES)
async def test_update_raises_409_when_not_draft(service, mock_market_repo, status):
    market = MarketFactory.build(status=status)
    mock_market_repo.get.return_value = market

    with pytest.raises(HTTPException) as exc_info:
        await service.update(market.id, _update_payload())
    assert exc_info.value.status_code == 409


async def test_update_raises_404_when_missing(service, mock_market_repo):
    mock_market_repo.get.return_value = None

    with pytest.raises(HTTPException) as exc_info:
        await service.update("missing", _update_payload())
    assert exc_info.value.status_code == 404


async def test_update_does_not_emit_any_event(service, mock_market_repo, mock_event_repo):
    market = MarketFactory.build(status=MarketStatus.DRAFT)
    mock_market_repo.get.return_value = market

    await service.update(market.id, _update_payload())

    mock_event_repo.add.assert_not_awaited()


async def test_partial_update_changes_only_provided_fields(service, mock_market_repo):
    market = MarketFactory.build(status=MarketStatus.DRAFT, title="Original", description="Original desc")
    mock_market_repo.get.return_value = market

    result = await service.partial_update(market.id, MarketPartialUpdate(title="Only title changed"))

    assert result.title == "Only title changed"
    assert result.description == "Original desc"


async def test_partial_update_does_not_emit_any_event(service, mock_market_repo, mock_event_repo):
    market = MarketFactory.build(status=MarketStatus.DRAFT)
    mock_market_repo.get.return_value = market

    await service.partial_update(market.id, MarketPartialUpdate(title="X"))

    mock_event_repo.add.assert_not_awaited()


async def test_delete_removes_market_when_draft(service, mock_market_repo):
    market = MarketFactory.build(status=MarketStatus.DRAFT)
    mock_market_repo.get.return_value = market

    await service.delete(market.id)

    mock_market_repo.delete.assert_awaited_once_with(market.id)


@pytest.mark.parametrize("status", NON_DRAFT_STATUSES)
async def test_delete_raises_409_when_not_draft(service, mock_market_repo, status):
    market = MarketFactory.build(status=status)
    mock_market_repo.get.return_value = market

    with pytest.raises(HTTPException) as exc_info:
        await service.delete(market.id)
    assert exc_info.value.status_code == 409


async def test_delete_raises_404_when_missing(service, mock_market_repo):
    mock_market_repo.get.return_value = None

    with pytest.raises(HTTPException) as exc_info:
        await service.delete("missing")
    assert exc_info.value.status_code == 404
