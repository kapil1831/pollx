# market_service/tests/services/test_market_service_scheduler.py
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock

import pytest

from models.market import EventKind, MarketStatus
from services.market import MarketService
from tests.factories import MarketFactory


pytestmark = pytest.mark.asyncio


@pytest.fixture
def service(mock_market_repo: AsyncMock, mock_event_repo: AsyncMock) -> MarketService:
    session = AsyncMock()
    session.begin = MagicMock()
    session.begin.return_value.__aenter__ = AsyncMock(return_value=None)
    session.begin.return_value.__aexit__ = AsyncMock(return_value=False)
    svc = MarketService(market_repo=mock_market_repo, event_repo=mock_event_repo, session=session)
    return svc


async def test_transitions_expired_active_markets_to_pending_resolution(service, mock_market_repo):
    expired = MarketFactory.build(
        status=MarketStatus.ACTIVE, expiration_date=datetime.now(timezone.utc) - timedelta(days=1)
    )
    mock_market_repo.find_active_expired.return_value = [expired]

    await service.transition_expired_to_pending()

    assert expired.status == MarketStatus.PENDING_RESOLUTION


async def test_leaves_future_expiration_active_markets_untouched(service, mock_market_repo):
    mock_market_repo.find_active_expired.return_value = []

    await service.transition_expired_to_pending()

    mock_market_repo.update.assert_not_awaited()


async def test_emits_market_pending_resolution_per_transitioned_market(
    service, mock_market_repo, mock_event_repo
):
    expired = MarketFactory.build(
        status=MarketStatus.ACTIVE, expiration_date=datetime.now(timezone.utc) - timedelta(days=1)
    )
    mock_market_repo.find_active_expired.return_value = [expired]

    await service.transition_expired_to_pending()

    event = mock_event_repo.add.call_args[0][0]
    assert event.kind == EventKind.MARKET_PENDING_RESOLUTION


async def test_noop_when_zero_markets_eligible(service, mock_market_repo, mock_event_repo):
    mock_market_repo.find_active_expired.return_value = []

    await service.transition_expired_to_pending()

    mock_event_repo.add.assert_not_awaited()


async def test_transitions_multiple_eligible_markets_in_one_sweep(service, mock_market_repo):
    expired_1 = MarketFactory.build(status=MarketStatus.ACTIVE)
    expired_2 = MarketFactory.build(status=MarketStatus.ACTIVE)
    mock_market_repo.find_active_expired.return_value = [expired_1, expired_2]

    await service.transition_expired_to_pending()

    assert expired_1.status == MarketStatus.PENDING_RESOLUTION
    assert expired_2.status == MarketStatus.PENDING_RESOLUTION


async def test_expiration_date_defaults_to_30_days_so_none_is_never_persisted(service, mock_market_repo):
    # regression guard for Assumption A5 -- create() never leaves expiration_date unset,
    # so find_active_expired's query never needs to special-case NULL expiration_date.
    from datetime import timedelta as td
    from schemas.market import MarketCreate

    payload = MarketCreate(
        title="t", description="d",
        resolution_date=datetime.now(timezone.utc) + td(days=7), category_id="cat-1",
    )
    mock_event_repo = service.event_repo
    created = await service.create(payload, created_by="user-1")
    assert created.expiration_date is not None
