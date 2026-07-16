# market_service/tests/services/test_market_service_actions.py
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import HTTPException

from models.market import EventKind, MarketStatus
from services.market import MarketService
from tests.factories import MarketFactory, OutcomeFactory


pytestmark = pytest.mark.asyncio

NON_DRAFT = [s for s in MarketStatus if s != MarketStatus.DRAFT]
NON_ACTIVE_OR_PENDING = [
    s for s in MarketStatus if s not in (MarketStatus.ACTIVE, MarketStatus.PENDING_RESOLUTION)
]
NON_PENDING = [s for s in MarketStatus if s != MarketStatus.PENDING_RESOLUTION]


@pytest.fixture
def service(mock_market_repo: AsyncMock, mock_event_repo: AsyncMock) -> MarketService:
    session = AsyncMock()
    session.begin = MagicMock()
    session.begin.return_value.__aenter__ = AsyncMock(return_value=None)
    session.begin.return_value.__aexit__ = AsyncMock(return_value=False)
    svc = MarketService(market_repo=mock_market_repo, event_repo=mock_event_repo, session=session)
    return svc


# --- approve ---

async def test_approve_transitions_draft_to_active(service, mock_market_repo):
    market = MarketFactory.build(status=MarketStatus.DRAFT)
    mock_market_repo.get.return_value = market

    result = await service.approve(market.id)

    assert result.status == MarketStatus.ACTIVE


@pytest.mark.parametrize("status", NON_DRAFT)
async def test_approve_raises_409_when_not_draft(service, mock_market_repo, status):
    market = MarketFactory.build(status=status)
    mock_market_repo.get.return_value = market

    with pytest.raises(HTTPException) as exc_info:
        await service.approve(market.id)
    assert exc_info.value.status_code == 409


async def test_approve_raises_404_when_missing(service, mock_market_repo):
    mock_market_repo.get.return_value = None

    with pytest.raises(HTTPException) as exc_info:
        await service.approve("missing")
    assert exc_info.value.status_code == 404


async def test_approve_emits_market_updated_event(service, mock_market_repo, mock_event_repo):
    market = MarketFactory.build(status=MarketStatus.DRAFT)
    mock_market_repo.get.return_value = market

    await service.approve(market.id)

    event = mock_event_repo.add.call_args[0][0]
    assert event.kind == EventKind.MARKET_UPDATED
    assert event.meta_data == {"status": "active"}


async def test_approve_does_not_persist_status_change_if_event_insert_fails(
    service, mock_market_repo, mock_event_repo
):
    market = MarketFactory.build(status=MarketStatus.DRAFT)
    mock_market_repo.get.return_value = market
    mock_event_repo.add.side_effect = RuntimeError("db error")

    with pytest.raises(RuntimeError):
        await service.approve(market.id)


# --- close ---

@pytest.mark.parametrize("status", [MarketStatus.ACTIVE, MarketStatus.PENDING_RESOLUTION])
async def test_close_transitions_to_closed(service, mock_market_repo, status):
    market = MarketFactory.build(status=status)
    mock_market_repo.get.return_value = market

    result = await service.close(market.id)

    assert result.status == MarketStatus.CLOSED


@pytest.mark.parametrize("status", NON_ACTIVE_OR_PENDING)
async def test_close_raises_409_for_other_statuses(service, mock_market_repo, status):
    market = MarketFactory.build(status=status)
    mock_market_repo.get.return_value = market

    with pytest.raises(HTTPException) as exc_info:
        await service.close(market.id)
    assert exc_info.value.status_code == 409


async def test_close_raises_404_when_missing(service, mock_market_repo):
    mock_market_repo.get.return_value = None

    with pytest.raises(HTTPException) as exc_info:
        await service.close("missing")
    assert exc_info.value.status_code == 404


async def test_close_emits_market_closed_event(service, mock_market_repo, mock_event_repo):
    market = MarketFactory.build(status=MarketStatus.ACTIVE)
    mock_market_repo.get.return_value = market

    await service.close(market.id)

    event = mock_event_repo.add.call_args[0][0]
    assert event.kind == EventKind.MARKET_CLOSED


# --- resolve ---

async def test_resolve_transitions_pending_to_resolved_and_sets_outcome(service, mock_market_repo):
    outcome = OutcomeFactory.build()
    market = MarketFactory.build(status=MarketStatus.PENDING_RESOLUTION)
    market.outcomes = [outcome]
    mock_market_repo.get.return_value = market

    result = await service.resolve(market.id, outcome.id)

    assert result.status == MarketStatus.RESOLVED
    assert result.resolution_outcome_id == outcome.id


async def test_resolve_overwrites_resolution_date_to_now(service, mock_market_repo):
    outcome = OutcomeFactory.build()
    original_resolution_date = None
    market = MarketFactory.build(status=MarketStatus.PENDING_RESOLUTION, resolution_date=original_resolution_date)
    market.outcomes = [outcome]
    mock_market_repo.get.return_value = market

    before = market.resolution_date
    result = await service.resolve(market.id, outcome.id)

    assert result.resolution_date != before
    assert result.resolution_date is not None


@pytest.mark.parametrize("status", NON_PENDING)
async def test_resolve_raises_409_when_not_pending_resolution(service, mock_market_repo, status):
    outcome = OutcomeFactory.build()
    market = MarketFactory.build(status=status)
    market.outcomes = [outcome]
    mock_market_repo.get.return_value = market

    with pytest.raises(HTTPException) as exc_info:
        await service.resolve(market.id, outcome.id)
    assert exc_info.value.status_code == 409


async def test_resolve_raises_404_when_market_missing(service, mock_market_repo):
    mock_market_repo.get.return_value = None

    with pytest.raises(HTTPException) as exc_info:
        await service.resolve("missing", "outcome-1")
    assert exc_info.value.status_code == 404


async def test_resolve_raises_400_when_outcome_belongs_to_different_market(service, mock_market_repo):
    other_outcome = OutcomeFactory.build(market_id="other-market")
    market = MarketFactory.build(status=MarketStatus.PENDING_RESOLUTION)
    market.outcomes = [OutcomeFactory.build(market_id=market.id)]
    mock_market_repo.get.return_value = market

    with pytest.raises(HTTPException) as exc_info:
        await service.resolve(market.id, other_outcome.id)
    assert exc_info.value.status_code == 400


async def test_resolve_raises_400_when_outcome_does_not_exist(service, mock_market_repo):
    market = MarketFactory.build(status=MarketStatus.PENDING_RESOLUTION)
    market.outcomes = [OutcomeFactory.build(market_id=market.id)]
    mock_market_repo.get.return_value = market

    with pytest.raises(HTTPException) as exc_info:
        await service.resolve(market.id, "does-not-exist")
    assert exc_info.value.status_code == 400


async def test_resolve_emits_market_resolved_event(service, mock_market_repo, mock_event_repo):
    outcome = OutcomeFactory.build()
    market = MarketFactory.build(status=MarketStatus.PENDING_RESOLUTION)
    market.outcomes = [outcome]
    mock_market_repo.get.return_value = market

    await service.resolve(market.id, outcome.id)

    event = mock_event_repo.add.call_args[0][0]
    assert event.kind == EventKind.MARKET_RESOLVED
