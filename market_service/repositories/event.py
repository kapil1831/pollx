from advanced_alchemy.repository import SQLAlchemyAsyncRepository
from sqlalchemy import select

from models.market import MarketEvent


class EventRepository(SQLAlchemyAsyncRepository[MarketEvent]):
    model_type = MarketEvent

    async def find(
        self, market_id: str | None = None, kind: str | None = None
    ) -> list[MarketEvent]:
        stmt = select(MarketEvent).order_by(MarketEvent.created_at.desc())
        if market_id is not None:
            stmt = stmt.where(MarketEvent.market_id == market_id)
        if kind is not None:
            stmt = stmt.where(MarketEvent.kind == kind)
        result = await self.session.execute(stmt)
        return list(result.scalars().all())
