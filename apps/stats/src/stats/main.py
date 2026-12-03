from contextlib import asynccontextmanager

from fastapi import FastAPI

from stats.config import create_collector, create_simulation
from stats.routes import (
    ingest_router,
    live_router,
    reports_router,
    service_router,
    simulation_router,
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    collector = create_collector()
    simulation = create_simulation(create_collector())
    app.state.collector = collector
    app.state.simulation = simulation
    yield


app = FastAPI(lifespan=lifespan)
app.include_router(ingest_router)
app.include_router(live_router)
app.include_router(reports_router)
app.include_router(simulation_router)
app.include_router(service_router)
