from fastapi import APIRouter

from dependencies.dependencies import MarketServiceDep
from schemas.market import MarketRead, ResolveRequest

router = APIRouter()


@router.post("/{market_id}/approve/", response_model=MarketRead)
async def approve_market(market_id: str, svc: MarketServiceDep):
    return await svc.approve(market_id)


@router.post("/{market_id}/close/", response_model=MarketRead)
async def close_market(market_id: str, svc: MarketServiceDep):
    return await svc.close(market_id)


@router.post("/{market_id}/resolve/", response_model=MarketRead)
async def resolve_market(market_id: str, payload: ResolveRequest, svc: MarketServiceDep):
    return await svc.resolve(market_id, payload.outcome_id)
