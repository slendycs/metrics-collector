from time import time

from fastapi import APIRouter, Depends, HTTPException

from models import PutResultDTO

from stats.collector import StatsCollector
from stats.config import get_collector
from stats.models import RejectPayload, TaskStatusPayload, TimelineEvent

ingest_router = APIRouter(tags=['Statistics ingest'])


@ingest_router.post('/intake/take', status_code=200)
async def intake_take(
    put: PutResultDTO,
    collector: StatsCollector = Depends(get_collector),
) -> None:
    """Принимает результат постановки заявки в буфер (Д1ОЗ3 / Д1ОО5)"""
    collector.record_intake(
        bid_id=put.bid_id,
        seq=put.seq,
        source_name=put.source_name,
        source_type=put.source_type,
        accepted=put.accepted,
        slot=put.slot,
        at=time(),
    )


@ingest_router.post('/webhooks/reject', status_code=200)
async def reject_webhook(
    payload: RejectPayload,
    collector: StatsCollector = Depends(get_collector),
) -> None:
    """Принимает сообщение о технической потере заявки"""
    collector.record_tech_reject(
        bid_id=payload.bid.id,
        source_name=payload.bid.source_name,
        source_type=payload.bid.source_type,
        at=time(),
    )


@ingest_router.post('/task-status', status_code=200)
async def task_status(
    payload: TaskStatusPayload,
    collector: StatsCollector = Depends(get_collector),
) -> None:
    """Принимает постановку заявки на прибор или завершение обслуживания"""
    bid = payload.bid
    at = payload.at.timestamp()

    if payload.status == 'taken':
        collector.record_taken(
            bid_id=bid.id,
            source_name=bid.source_name,
            source_type=bid.source_type,
            worker_id=payload.worker_id,
            slot=payload.slot,
            wait=payload.duration,
            at=at,
        )
    elif payload.status == 'done':
        collector.record_done(
            bid_id=bid.id,
            source_name=bid.source_name,
            source_type=bid.source_type,
            worker_id=payload.worker_id,
            service=payload.duration,
            at=at,
        )
    else:
        raise HTTPException(422, f'Unknown status: {payload.status}')


@ingest_router.get('/timeline', response_model=list[TimelineEvent], status_code=200)
async def timeline(
    collector: StatsCollector = Depends(get_collector),
) -> list[TimelineEvent]:
    """Отдаёт календарь событий (ОД3)"""
    return collector.timeline()
