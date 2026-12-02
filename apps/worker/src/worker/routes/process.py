from fastapi import APIRouter, Depends, HTTPException

from models import WorkerBidDTO

from worker.config import get_worker
from worker.worker import Worker

process_router = APIRouter(tags=['Worker endpoints'])


@process_router.post('/process', status_code=202)
async def process_bid(
    bid: WorkerBidDTO,
    worker: Worker = Depends(get_worker),
) -> None:
    """Принимает заявку на обработку; 409, если воркер уже занят"""
    if worker.busy:
        raise HTTPException(409, 'Worker is busy')

    worker.run(bid.to_obj())
