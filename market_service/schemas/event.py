from datetime import datetime

from pydantic import BaseModel, ConfigDict


class EventRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    kind: str
    market_id: str
    meta_data: dict
    created_at: datetime
