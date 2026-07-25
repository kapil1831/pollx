# market_service/tests/models/test_market_models.py
import pytest
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from models.market import Outcome
from tests.factories import MarketCategoryFactory, MarketFactory, OutcomeFactory


pytestmark = pytest.mark.asyncio


async def test_category_name_uniqueness_is_case_insensitive(db_session: AsyncSession):
    db_session.add(MarketCategoryFactory.build(name="Politics"))
    await db_session.flush()
    db_session.add(MarketCategoryFactory.build(name="POLITICS"))
    with pytest.raises(IntegrityError):
        await db_session.flush()


async def test_deleting_market_cascades_to_its_outcomes(db_session: AsyncSession):
    category = MarketCategoryFactory.build(name="Sports")
    db_session.add(category)
    await db_session.flush()

    market = MarketFactory.build(category_id=category.id)
    market.outcomes = [OutcomeFactory.build(name="yes"), OutcomeFactory.build(name="no")]
    db_session.add(market)
    await db_session.flush()
    market_id = market.id

    await db_session.delete(market)
    await db_session.flush()

    remaining = (
        await db_session.execute(
            Outcome.__table__.select().where(Outcome.market_id == market_id)
        )
    ).fetchall()
    assert remaining == []
