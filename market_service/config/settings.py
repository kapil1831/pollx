from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    app_name: str = "Market Service"
    debug: bool = True
    database_url: str = "postgresql+asyncpg://user:password@localhost/market_db"
    redis_url: str = "redis://localhost:6379"

    class Config:
        env_file = ".env"


settings = Settings()
