# market_service/tests/services/test_event_service.py
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from models.market import EventKind
from services.event import EventService
from tests.factories import MarketEventFactory


pytestmark = pytest.mark.asyncio


@pytest.fixture
def service(mock_event_repo: AsyncMock) -> EventService:
    svc = EventService(session=MagicMock())
    svc._repository_instance = mock_event_repo
    return svc


async def test_list_filters_by_market_id_kind_and_both(service, mock_event_repo):
    mock_event_repo.find.return_value = [MarketEventFactory.build()]

    await service.list(market_id="m-1")
    mock_event_repo.find.assert_awaited_with(market_id="m-1", kind=None)

    await service.list(kind="MARKET_CREATED")
    mock_event_repo.find.assert_awaited_with(market_id=None, kind="MARKET_CREATED")

    await service.list(market_id="m-1", kind="MARKET_CREATED")
    mock_event_repo.find.assert_awaited_with(market_id="m-1", kind="MARKET_CREATED")


async def test_publish_calls_redis_with_correct_payload(service):
    with patch("services.event.get_redis_client") as mock_get_client:
        mock_redis = AsyncMock()
        mock_get_client.return_value = mock_redis

        await EventService.publish("m-1", EventKind.MARKET_UPDATED, {"status": "active"})

        mock_redis.xadd.assert_awaited_once()
        args, kwargs = mock_redis.xadd.call_args
        assert "market_id" in str(args) or "market_id" in str(kwargs)


async def test_publish_is_best_effort_and_swallows_redis_failure(service):
    with patch("services.event.get_redis_client") as mock_get_client:
        mock_redis = AsyncMock()
        mock_redis.xadd.side_effect = ConnectionError("redis down")
        mock_get_client.return_value = mock_redis

        # must not raise
        await EventService.publish("m-1", EventKind.MARKET_UPDATED, {"status": "active"})
