from advanced_alchemy.repository import SQLAlchemyAsyncRepository
from sqlalchemy import func, select

from models.market import Market, MarketCategory


class CategoryRepository(SQLAlchemyAsyncRepository[MarketCategory]):
    model_type = MarketCategory

    async def count_markets_referencing(self, category_id: str) -> int:
        result = await self.session.execute(
            select(func.count()).select_from(Market).where(Market.category_id == category_id)
        )
        return result.scalar_one()
