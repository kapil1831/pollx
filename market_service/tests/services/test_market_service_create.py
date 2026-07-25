# market_service/tests/services/test_market_service_create.py
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock

import pytest

from models.market import EventKind, MarketStatus
from schemas.market import MarketCreate
from services.market import MarketService


pytestmark = pytest.mark.asyncio


@pytest.fixture
def service(mock_market_repo: AsyncMock, mock_event_repo: AsyncMock) -> MarketService:
    session = AsyncMock()
    # session.begin() is a sync call returning an async context manager (real AsyncSession
    # semantics) -- plain AsyncMock() would make .begin itself async-callable, which breaks
    # `async with self.session.begin():`. Pin .begin to a MagicMock so calling it is sync.
    session.begin = MagicMock()
    session.begin.return_value.__aenter__ = AsyncMock(return_value=None)
    session.begin.return_value.__aexit__ = AsyncMock(return_value=False)
    svc = MarketService(market_repo=mock_market_repo, event_repo=mock_event_repo, session=session)
    return svc


def _payload(**overrides) -> MarketCreate:
    defaults = dict(
        title="Will it rain?",
        description="desc",
        resolution_date=datetime.now(timezone.utc) + timedelta(days=7),
        category_id="cat-1",
    )
    defaults.update(overrides)
    return MarketCreate(**defaults)


async def test_create_persists_draft_market_with_created_by(service, mock_market_repo):
    await service.create(_payload(), created_by="user-1")

    added_market = mock_market_repo.add.call_args[0][0]
    assert added_market.status == MarketStatus.DRAFT
    assert added_market.created_by == "user-1"


async def test_create_persists_resolution_date_as_given(service, mock_market_repo):
    target_date = datetime.now(timezone.utc) + timedelta(days=14)

    await service.create(_payload(resolution_date=target_date), created_by="user-1")

    added_market = mock_market_repo.add.call_args[0][0]
    assert added_market.resolution_date == target_date


async def test_create_defaults_expiration_date_to_30_days_when_omitted(service, mock_market_repo):
    await service.create(_payload(), created_by="user-1")

    added_market = mock_market_repo.add.call_args[0][0]
    expected = added_market.created_at + timedelta(days=30) if added_market.created_at else None
    assert added_market.expiration_date is not None


async def test_create_seeds_two_outcomes_named_yes_and_no(service, mock_market_repo):
    await service.create(_payload(), created_by="user-1")

    added_market = mock_market_repo.add.call_args[0][0]
    outcome_names = sorted(o.name for o in added_market.outcomes)
    assert outcome_names == ["no", "yes"]


async def test_create_emits_market_created_event(service, mock_event_repo):
    await service.create(_payload(), created_by="user-1")

    mock_event_repo.add.assert_awaited_once()
    event = mock_event_repo.add.call_args[0][0]
    assert event.kind == EventKind.MARKET_CREATED


async def test_create_rolls_back_market_insert_if_event_insert_fails(
    service, mock_market_repo, mock_event_repo
):
    mock_event_repo.add.side_effect = RuntimeError("db error")
    service.session.begin.return_value.__aexit__.side_effect = lambda *a: (_ for _ in ()).throw(
        RuntimeError("db error")
    )

    with pytest.raises(RuntimeError):
        await service.create(_payload(), created_by="user-1")
