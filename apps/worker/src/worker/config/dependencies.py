from typing import TYPE_CHECKING

from fastapi import Request

from .config import settings

if TYPE_CHECKING:
    from worker.worker import Worker


def get_worker(request: Request) -> 'Worker':
    """FastAPI-зависимость: отдаёт воркер, созданный в lifespan"""
    return request.app.state.worker


def create_worker() -> 'Worker':
    """Создаёт воркер и его клиентов из настроек"""
    from worker.clients.alerts import AlertClient
    from worker.clients.timeseries import TimeSeriesDbClient
    from worker.worker import Worker

    return Worker(
        worker_id=settings.worker_id,
        priority=settings.priority,
        mean_service_time=settings.mean_service_time,
        anomaly_prob=settings.anomaly_prob,
        dispatcher_url=settings.dispatcher_url,
        worker_url=settings.worker_url,
        db_client=TimeSeriesDbClient(settings.db_url),
        alerts_client=AlertClient(settings.pagerduty_url),
    )
