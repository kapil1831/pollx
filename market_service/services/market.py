from fastapi import HTTPException

from models.market import MarketStatus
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

    async def list_markets(self, filters: dict):
        raise NotImplementedError

    async def get_by_id(self, market_id: str):
        raise NotImplementedError

    async def create(self, payload: MarketCreate, created_by: str):
        raise NotImplementedError

    async def update(self, market_id: str, payload: MarketUpdate):
        raise NotImplementedError

    async def partial_update(self, market_id: str, payload: MarketPartialUpdate):
        raise NotImplementedError

    async def delete(self, market_id: str) -> None:
        raise NotImplementedError

    async def approve(self, market_id: str):
        raise NotImplementedError

    async def close(self, market_id: str):
        raise NotImplementedError

    async def resolve(self, market_id: str, outcome_id: str):
        raise NotImplementedError

    async def transition_expired_to_pending(self) -> None:
        raise NotImplementedError
