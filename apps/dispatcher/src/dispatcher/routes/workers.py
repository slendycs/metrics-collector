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


@workers_router.get('/workers', status_code=200)
async def list_workers(
    manager: WorkerManager = Depends(get_manager),
) -> list[dict]:
    """Диагностика: зарегистрированные воркеры и их состояние"""
    return [
        {
            'worker_id': worker.id,
            'url': worker.url,
            'priority': worker.priority,
            'status': worker.status.value,
            'current_bid_id': (
                worker.current_bid.id if worker.current_bid else None
            ),
            'started_at': (
                worker.started_at.isoformat() if worker.started_at else None
            ),
        }
        for worker in manager.workers
    ]
