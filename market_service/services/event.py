import logging

from repositories.event import EventRepository

logger = logging.getLogger(__name__)


def get_redis_client():
    """Thin seam so tests can patch this instead of a real Redis connection."""
    import redis.asyncio as redis

    return redis.Redis()


class EventService:
    def __init__(self, event_repo: EventRepository):
        self.event_repo = event_repo

    async def list(self, market_id: str | None = None, kind: str | None = None):
        return await self.event_repo.find(market_id=market_id, kind=kind)

    async def get(self, event_id: str):
        return await self.event_repo.get(event_id)

    async def delete(self, event_id: str) -> None:
        await self.event_repo.delete(event_id)

    @staticmethod
    async def publish(market_id: str, kind, meta: dict) -> None:
        try:
            client = get_redis_client()
            await client.xadd(
                "market_events", {"market_id": market_id, "kind": str(kind), **meta}
            )
        except Exception:
            logger.warning(
                "Redis publish failed for market_id=%s kind=%s", market_id, kind, exc_info=True
            )
