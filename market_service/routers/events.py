from fastapi import APIRouter, status

from dependencies.dependencies import EventServiceDep
from schemas.event import EventRead

router = APIRouter(prefix="/market_events", tags=["Market Events"])


@router.get("/", response_model=list[EventRead])
async def list_events(
    svc: EventServiceDep, market_id: str | None = None, kind: str | None = None
):
    return await svc.list(market_id=market_id, kind=kind)


@router.get("/{event_id}/", response_model=EventRead)
async def get_event(event_id: str, svc: EventServiceDep):
    return await svc.get(event_id)


@router.delete("/{event_id}/", status_code=status.HTTP_204_NO_CONTENT)
async def delete_event(event_id: str, svc: EventServiceDep):
    await svc.delete(event_id)
