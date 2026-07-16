from datetime import datetime

from advanced_alchemy.repository import SQLAlchemyAsyncRepository
from sqlalchemy import select

from models.market import Market, MarketStatus


class MarketRepository(SQLAlchemyAsyncRepository[Market]):
    model_type = Market

    async def list_markets(self, filters: dict) -> list[Market]:
        stmt = select(Market)
        if filters.get("status") is not None:
            stmt = stmt.where(Market.status == filters["status"])
        if filters.get("category_id") is not None:
            stmt = stmt.where(Market.category_id == filters["category_id"])
        result = await self.session.execute(stmt)
        return list(result.scalars().all())

    async def find_active_expired(self, before: datetime) -> list[Market]:
        stmt = select(Market).where(
            Market.status == MarketStatus.ACTIVE, Market.expiration_date < before
        )
        result = await self.session.execute(stmt)
        return list(result.scalars().all())
