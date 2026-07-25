import asyncio

from db.database import async_session_factory
from repositories.event import EventRepository
from repositories.market import MarketRepository
from services.market import MarketService


async def expiry_sweep() -> None:
    while True:
        async with async_session_factory() as session:
            svc = MarketService(
                market_repo=MarketRepository(session=session),
                event_repo=EventRepository(session=session),
                session=session,
            )
            await svc.transition_expired_to_pending()
        await asyncio.sleep(60)
