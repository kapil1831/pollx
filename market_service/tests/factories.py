import uuid
from datetime import datetime, timedelta, timezone

import factory

from models.market import Market, MarketCategory, MarketEvent, MarketStatus, Outcome


class MarketCategoryFactory(factory.alchemy.SQLAlchemyModelFactory):
    class Meta:
        model = MarketCategory
        sqlalchemy_session = None
        sqlalchemy_session_persistence = "commit"

    # DB-generated in production (BaseModel.id's column default fires on INSERT only), but
    # .build() never inserts, so endpoint/service tests that serialize a built-not-persisted
    # instance directly (mocked service return values) need a real id to satisfy schemas
    # declaring `id`/`market_id` as non-optional `str`. See plan deviation note.
    id = factory.LazyFunction(lambda: str(uuid.uuid4()))
    name = factory.Sequence(lambda n: f"Category {n}")


class MarketFactory(factory.alchemy.SQLAlchemyModelFactory):
    class Meta:
        model = Market
        sqlalchemy_session = None
        sqlalchemy_session_persistence = "commit"

    id = factory.LazyFunction(lambda: str(uuid.uuid4()))
    title = factory.Sequence(lambda n: f"Market {n}")
    description = "desc"
    category_id = factory.Sequence(lambda n: f"cat-{n}")
    status = MarketStatus.DRAFT
    resolution_date = factory.LazyFunction(lambda: datetime.now(timezone.utc) + timedelta(days=7))
    expiration_date = factory.LazyFunction(lambda: datetime.now(timezone.utc) + timedelta(days=30))
    created_by = "user-1"


class OutcomeFactory(factory.alchemy.SQLAlchemyModelFactory):
    class Meta:
        model = Outcome
        sqlalchemy_session = None
        sqlalchemy_session_persistence = "commit"

    id = factory.LazyFunction(lambda: str(uuid.uuid4()))
    market_id = factory.Sequence(lambda n: f"market-{n}")
    name = factory.Sequence(lambda n: f"outcome-{n}")


class MarketEventFactory(factory.alchemy.SQLAlchemyModelFactory):
    class Meta:
        model = MarketEvent
        sqlalchemy_session = None
        sqlalchemy_session_persistence = "commit"

    id = factory.LazyFunction(lambda: str(uuid.uuid4()))
    kind = "MARKET_CREATED"
    market_id = factory.Sequence(lambda n: f"market-{n}")
    meta_data = factory.LazyFunction(dict)
    # created_at is also a DB-only default (BaseModel.created_at fires on INSERT); EventRead
    # requires a non-optional created_at, so .build()-only tests need it set explicitly too.
    created_at = factory.LazyFunction(lambda: datetime.now(timezone.utc))
