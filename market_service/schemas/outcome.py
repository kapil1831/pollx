from pydantic import BaseModel, ConfigDict


class OutcomeRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    market_id: str
    name: str
