import asyncio
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from routers.categories import router as categories_router
from routers.events import router as events_router
from routers.markets import router as markets_router
from scheduler import expiry_sweep


@asynccontextmanager
async def lifespan(app: FastAPI):
    task = asyncio.create_task(expiry_sweep())
    yield
    task.cancel()


app = FastAPI(title="Market Service", lifespan=lifespan)


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError):
    return JSONResponse(status_code=400, content={"detail": jsonable_encoder(exc.errors())})


app.include_router(categories_router)
app.include_router(events_router)
app.include_router(markets_router)


@app.get("/")
def market():
    return {"msg": "market service"}


@app.get("/health")
def health_check():
    return {"status": "ok"}
