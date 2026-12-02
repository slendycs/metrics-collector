from contextlib import asynccontextmanager

from fastapi import FastAPI
from httpx import HTTPError

from worker.config import create_worker, logger
from worker.routes import process_router, service_router


@asynccontextmanager
async def lifespan(app: FastAPI):
    worker = create_worker()
    try:
        await worker.register()
    except HTTPError as err:
        logger.critical(f'Failed to register worker in dispatcher: {err}')
        raise

    app.state.worker = worker
    try:
        yield
    finally:
        await worker.shutdown()


app = FastAPI(lifespan=lifespan)
app.include_router(process_router)
app.include_router(service_router)
