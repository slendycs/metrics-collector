from fastapi import APIRouter, Depends

from dispatcher.config import get_manager
from dispatcher.manager import WorkerManager
from dispatcher.models import WorkerRegistration, WorkerStatusUpdate
from dispatcher.worker import WorkerClient

workers_router = APIRouter(tags=['Worker dispatcher'])


@workers_router.post('/register', status_code=200)
async def register_worker(
    payload: WorkerRegistration,
    manager: WorkerManager = Depends(get_manager),
) -> None:
    """Регистрирует воркер и пробует сразу выдать ему заявку (Д2П1)"""
    worker = WorkerClient(
        worker_id=payload.worker_id,
        url=payload.url,
        priority=payload.priority,
    )
    await manager.add_worker(worker)


@workers_router.post('/update-status', status_code=200)
async def update_worker_status(
    payload: WorkerStatusUpdate,
    manager: WorkerManager = Depends(get_manager),
) -> None:
    """Принимает освобождение воркера и запускает диспетчеризацию"""
    await manager.on_worker_free(
        worker_id=payload.worker_id,
        task_id=payload.task_id,
        t_service=payload.t_service,
    )
