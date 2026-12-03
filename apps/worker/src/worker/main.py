import asyncio
from contextlib import asynccontextmanager

from fastapi import FastAPI
from httpx import HTTPError

from worker.config import create_worker, logger, settings
from worker.routes import process_router, service_router
from worker.worker import Worker


async def _register_loop(worker: Worker, interval: float) -> None:
    """Периодически регистрирует воркер, чтобы пережить перезапуск ДВ"""
    registered = False
    while True:
        try:
            await worker.register()
            if not registered:
                logger.info(
                    f'Worker {worker.id} registered in dispatcher '
                    f'(interval {interval}s)'
                )
            registered = True
        except HTTPError as err:
            if registered:
                logger.warning(f'Lost dispatcher registration: {err}')
            else:
                logger.warning(
                    f'Dispatcher is unavailable, retry in {interval}s: {err}'
                )
            registered = False
        await asyncio.sleep(interval)


@asynccontextmanager
async def lifespan(app: FastAPI):
    worker = create_worker()
    app.state.worker = worker
    task = asyncio.create_task(_register_loop(worker, settings.register_interval))
    try:
        yield
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        await worker.shutdown()


app = FastAPI(lifespan=lifespan)
app.include_router(process_router)
app.include_router(service_router)