import enum
from datetime import datetime

from sqlalchemy import JSON, DateTime, ForeignKey, Index, String, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from models.base import BaseModel


class MarketStatus(str, enum.Enum):
    DRAFT = "draft"
    ACTIVE = "active"
    PENDING_RESOLUTION = "pending_resolution"
    RESOLVED = "resolved"
    CLOSED = "closed"
    REJECTED = "rejected"


class EventKind(str, enum.Enum):
    MARKET_CREATED = "MARKET_CREATED"
    MARKET_UPDATED = "MARKET_UPDATED"
    MARKET_PENDING_RESOLUTION = "MARKET_PENDING_RESOLUTION"
    MARKET_CLOSED = "MARKET_CLOSED"
    MARKET_RESOLVED = "MARKET_RESOLVED"


class MarketCategory(BaseModel):
    __tablename__ = "market_category"
    __table_args__ = (
        Index("ix_market_category_name_lower", func.lower("name"), unique=True),
    )

    name: Mapped[str] = mapped_column(String, nullable=False)


class Market(BaseModel):
    __tablename__ = "market"

    title: Mapped[str] = mapped_column(String, nullable=False)
    description: Mapped[str] = mapped_column(String, nullable=False)
    category_id: Mapped[str] = mapped_column(ForeignKey("market_category.id"), nullable=False)
    status: Mapped[MarketStatus] = mapped_column(String, nullable=False, default=MarketStatus.DRAFT)
    expiration_date: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    resolution_date: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    resolution_outcome_id: Mapped[str | None] = mapped_column(
        ForeignKey("outcome.id", use_alter=True, name="fk_market_resolution_outcome_id"),
        nullable=True,
    )
    created_by: Mapped[str] = mapped_column(String, nullable=False)

    category: Mapped["MarketCategory"] = relationship(foreign_keys=[category_id])
    outcomes: Mapped[list["Outcome"]] = relationship(
        foreign_keys="Outcome.market_id",
        cascade="all, delete-orphan",
        back_populates="market",
    )
    events: Mapped[list["MarketEvent"]] = relationship(
        cascade="all, delete-orphan", back_populates="market"
    )


class Outcome(BaseModel):
    __tablename__ = "outcome"

    market_id: Mapped[str] = mapped_column(ForeignKey("market.id"), nullable=False)
    name: Mapped[str] = mapped_column(String, nullable=False)

    market: Mapped["Market"] = relationship(foreign_keys=[market_id], back_populates="outcomes")


class MarketEvent(BaseModel):
    __tablename__ = "market_events"

    kind: Mapped[EventKind] = mapped_column(String, nullable=False)
    market_id: Mapped[str] = mapped_column(ForeignKey("market.id"), nullable=False)
    meta_data: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)

    market: Mapped["Market"] = relationship(back_populates="events")
