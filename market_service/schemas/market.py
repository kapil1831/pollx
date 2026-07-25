from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator

from schemas.outcome import OutcomeRead


class MarketCreate(BaseModel):
    title: str
    description: str
    resolution_date: datetime
    expiration_date: datetime | None = None
    category_id: str

    @field_validator("title", "description")
    @classmethod
    def not_blank(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("must not be blank")
        return v


class MarketUpdate(MarketCreate):
    pass


class MarketPartialUpdate(BaseModel):
    title: str | None = None
    description: str | None = None
    resolution_date: datetime | None = None
    expiration_date: datetime | None = None
    category_id: str | None = None

    @field_validator("title", "description")
    @classmethod
    def not_blank(cls, v: str | None) -> str | None:
        if v is not None and not v.strip():
            raise ValueError("must not be blank")
        return v


class ResolveRequest(BaseModel):
    outcome_id: str


class MarketRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    market_id: str = Field(validation_alias="id", serialization_alias="market_id")
    title: str
    description: str
    category_id: str
    status: str
    expiration_date: datetime | None
    resolution_date: datetime
    resolution_outcome_id: str | None
    created_by: str


class MarketListEnvelope(BaseModel):
    total: int
    count: int
    page: int
    total_page: int
    data: list[MarketRead]
