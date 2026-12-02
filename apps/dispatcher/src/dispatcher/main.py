import asyncio
from contextlib import asynccontextmanager

from fastapi import FastAPI

from buffer import BufferException

from dispatcher.config import create_buffer, logger, settings
from dispatcher.manager import WorkerManager
from dispatcher.routes import service_router, workers_router
from dispatcher.stats import DispatcherStatsClient


async def _watchdog_loop(manager: WorkerManager, interval: float) -> None:
    while True:
        await asyncio.sleep(interval)
        try:
            await manager.watchdog()
        except Exception as err:  # noqa: BLE001 - watchdog не должен умирать
            logger.error(f'Watchdog iteration failed: {err}')


@asynccontextmanager
async def lifespan(app: FastAPI):
    buffer = create_buffer()
    tasks: list[asyncio.Task] = []
    try:
        await buffer.ping()
        manager = WorkerManager(
            buffer=buffer,
            stats_client=DispatcherStatsClient(settings.stats_server_url),
            watchdog_interval=settings.watchdog_interval,
            task_timeout=settings.task_timeout,
        )
        app.state.buffer = buffer
        app.state.manager = manager

        tasks = [
            asyncio.create_task(buffer.subscribe(manager.on_buffer_updated)),
            asyncio.create_task(
                _watchdog_loop(manager, settings.watchdog_interval)
            ),
        ]
        yield
    except BufferException as err:
        logger.critical(f'Failed to connect to Buffer: {err}')
        raise
    finally:
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        await buffer.aclose()


app = FastAPI(lifespan=lifespan)
app.include_router(workers_router)
app.include_router(service_router)
