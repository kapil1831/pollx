from typing import AsyncGenerator, Annotated

from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncSession

from db.database import get_session
from repositories.event import EventRepository
from repositories.market import MarketRepository
from services.category import CategoryService
from services.event import EventService
from services.market import MarketService

DatabaseSession = Annotated[AsyncSession, Depends(get_session)]


async def provide_category_service(session: DatabaseSession) -> AsyncGenerator[CategoryService, None]:
    async with CategoryService.new(session=session) as service:
        yield service


async def provide_event_service(session: DatabaseSession) -> AsyncGenerator[EventService, None]:
    async with EventService.new(session=session) as service:
        yield service


def provide_market_service(session: DatabaseSession) -> MarketService:
    return MarketService(
        market_repo=MarketRepository(session=session),
        event_repo=EventRepository(session=session),
        session=session,
    )


CategoryServiceDep = Annotated[CategoryService, Depends(provide_category_service)]
EventServiceDep = Annotated[EventService, Depends(provide_event_service)]
MarketServiceDep = Annotated[MarketService, Depends(provide_market_service)]
