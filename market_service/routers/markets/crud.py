from fastapi import APIRouter, status

from dependencies.dependencies import MarketServiceDep
from schemas.market import (
    MarketCreate,
    MarketListEnvelope,
    MarketPartialUpdate,
    MarketRead,
    MarketUpdate,
)
from schemas.outcome import OutcomeRead

router = APIRouter()


@router.get("/", response_model=MarketListEnvelope)
async def list_markets(
    svc: MarketServiceDep, status: str | None = None, category: str | None = None
):
    markets = await svc.list_markets({"status": status, "category_id": category})
    items = [MarketRead.model_validate(m) for m in markets]
    return MarketListEnvelope(total=len(items), count=len(items), page=1, total_page=1, data=items)


@router.post("/", response_model=MarketRead, status_code=status.HTTP_201_CREATED)
async def create_market(payload: MarketCreate, svc: MarketServiceDep):
    return await svc.create(payload, created_by="user-1")


@router.get("/{market_id}/", response_model=MarketRead)
async def get_market(market_id: str, svc: MarketServiceDep):
    return await svc.get_by_id(market_id)


@router.get("/{market_id}/outcomes/", response_model=list[OutcomeRead])
async def get_market_outcomes(market_id: str, svc: MarketServiceDep):
    market = await svc.get_by_id(market_id)
    return market.outcomes


@router.put("/{market_id}/", response_model=MarketRead)
async def replace_market(market_id: str, payload: MarketUpdate, svc: MarketServiceDep):
    return await svc.update(market_id, payload)


@router.patch("/{market_id}/", response_model=MarketRead)
async def update_market(market_id: str, payload: MarketPartialUpdate, svc: MarketServiceDep):
    return await svc.partial_update(market_id, payload)


@router.delete("/{market_id}/", status_code=status.HTTP_204_NO_CONTENT)
async def delete_market(market_id: str, svc: MarketServiceDep):
    await svc.delete(market_id)
