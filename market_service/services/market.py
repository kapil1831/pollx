from datetime import datetime, timedelta, timezone

from fastapi import HTTPException

from models.market import EventKind, Market, MarketEvent, MarketStatus, Outcome
from repositories.event import EventRepository
from repositories.market import MarketRepository
from schemas.market import MarketCreate, MarketPartialUpdate, MarketUpdate

VALID_TRANSITIONS: dict[MarketStatus, set[MarketStatus]] = {
    MarketStatus.DRAFT: {MarketStatus.ACTIVE, MarketStatus.REJECTED},
    MarketStatus.ACTIVE: {MarketStatus.PENDING_RESOLUTION, MarketStatus.CLOSED},
    MarketStatus.PENDING_RESOLUTION: {MarketStatus.RESOLVED, MarketStatus.CLOSED},
    MarketStatus.RESOLVED: set(),
    MarketStatus.CLOSED: set(),
    MarketStatus.REJECTED: set(),
}


def _assert_transition(market, target: MarketStatus) -> None:
    if target not in VALID_TRANSITIONS[market.status]:
        raise HTTPException(409, f"Cannot transition {market.status} -> {target}")


class MarketService:
    def __init__(self, market_repo: MarketRepository, event_repo: EventRepository, session):
        self.market_repo = market_repo
        self.event_repo = event_repo
        self.session = session

    async def list_markets(self, filters: dict) -> list[Market]:
        return await self.market_repo.list_markets(filters)

    async def get_by_id(self, market_id: str) -> Market:
        market = await self.market_repo.get(market_id)
        if market is None:
            raise HTTPException(404, "Market not found")
        return market

    async def create(self, payload: MarketCreate, created_by: str) -> Market:
        expiration_date = payload.expiration_date
        if expiration_date is None:
            expiration_date = datetime.now(timezone.utc) + timedelta(days=30)

        market = Market(
            title=payload.title,
            description=payload.description,
            category_id=payload.category_id,
            status=MarketStatus.DRAFT,
            resolution_date=payload.resolution_date,
            expiration_date=expiration_date,
            created_by=created_by,
        )
        market.outcomes = [Outcome(name="yes"), Outcome(name="no")]

        async with self.session.begin():
            await self.market_repo.add(market, auto_commit=False)
            await self.event_repo.add(
                MarketEvent(market_id=market.id, kind=EventKind.MARKET_CREATED, meta_data={}),
                auto_commit=False,
            )
        return market

    async def update(self, market_id: str, payload: MarketUpdate) -> Market:
        market = await self.get_by_id(market_id)
        if market.status != MarketStatus.DRAFT:
            raise HTTPException(409, "Market is not in DRAFT status")
        market.title = payload.title
        market.description = payload.description
        market.resolution_date = payload.resolution_date
        market.expiration_date = payload.expiration_date
        market.category_id = payload.category_id
        await self.market_repo.update(market)
        return market

    async def partial_update(self, market_id: str, payload: MarketPartialUpdate) -> Market:
        market = await self.get_by_id(market_id)
        if market.status != MarketStatus.DRAFT:
            raise HTTPException(409, "Market is not in DRAFT status")
        for field in ("title", "description", "resolution_date", "expiration_date", "category_id"):
            value = getattr(payload, field)
            if value is not None:
                setattr(market, field, value)
        await self.market_repo.update(market)
        return market

    async def delete(self, market_id: str) -> None:
        market = await self.get_by_id(market_id)
        if market.status != MarketStatus.DRAFT:
            raise HTTPException(409, "Market is not in DRAFT status")
        await self.market_repo.delete(market_id)

    async def approve(self, market_id: str) -> Market:
        market = await self.get_by_id(market_id)
        _assert_transition(market, MarketStatus.ACTIVE)
        async with self.session.begin():
            market.status = MarketStatus.ACTIVE
            await self.market_repo.update(market, auto_commit=False)
            await self.event_repo.add(
                MarketEvent(
                    market_id=market_id, kind=EventKind.MARKET_UPDATED, meta_data={"status": "active"}
                ),
                auto_commit=False,
            )
        return market

    async def close(self, market_id: str) -> Market:
        market = await self.get_by_id(market_id)
        _assert_transition(market, MarketStatus.CLOSED)
        async with self.session.begin():
            market.status = MarketStatus.CLOSED
            await self.market_repo.update(market, auto_commit=False)
            await self.event_repo.add(
                MarketEvent(market_id=market_id, kind=EventKind.MARKET_CLOSED, meta_data={}),
                auto_commit=False,
            )
        return market

    async def resolve(self, market_id: str, outcome_id: str) -> Market:
        market = await self.get_by_id(market_id)
        _assert_transition(market, MarketStatus.RESOLVED)

        valid_outcome_ids = {o.id for o in market.outcomes}
        if outcome_id not in valid_outcome_ids:
            raise HTTPException(400, "outcome_id does not belong to this market")

        async with self.session.begin():
            market.status = MarketStatus.RESOLVED
            market.resolution_outcome_id = outcome_id
            market.resolution_date = datetime.now(timezone.utc)
            await self.market_repo.update(market, auto_commit=False)
            await self.event_repo.add(
                MarketEvent(market_id=market_id, kind=EventKind.MARKET_RESOLVED, meta_data={}),
                auto_commit=False,
            )
        return market

    async def transition_expired_to_pending(self) -> None:
        expired_markets = await self.market_repo.find_active_expired(datetime.now(timezone.utc))
        for market in expired_markets:
            async with self.session.begin():
                market.status = MarketStatus.PENDING_RESOLUTION
                await self.market_repo.update(market, auto_commit=False)
                await self.event_repo.add(
                    MarketEvent(
                        market_id=market.id,
                        kind=EventKind.MARKET_PENDING_RESOLUTION,
                        meta_data={},
                    ),
                    auto_commit=False,
                )
